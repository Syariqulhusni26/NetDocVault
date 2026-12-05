"""
Phase 1 Foundation Tests for NetDocVault AI Document Assistant (RAG).
Covers feature flags, graceful degradation, RBAC, clearance levels,
cloud classification guard, secret masking, FTS5 tokenizer, and healthchecks.
"""
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
from sqlalchemy import text

from models import (
    db, User, Category, Document, DocumentVersion,
    Permission, UserPermission, CategoryAccess,
    DocChunk, AuditLog, AISetting,
)
from services.permissions import get_accessible_document_ids
from app.ai.security import (
    get_ai_accessible_document_ids,
    mask_secrets,
    user_can_access_classification,
)
from app.ai.providers.base import ChatMessage, ClassificationViolationError
from app.ai.providers.ollama import OllamaProvider
from app.ai.providers.openai_compat import ensure_cloud_classification_allowed


def test_health_endpoint_ok_when_ai_disabled(client):
    res = client.get('/health')
    assert res.status_code == 200
    data = res.get_json()
    assert data['status'] == 'ok'
    assert data['database'] == 'ok'
    assert data['ai_enabled'] is False


def test_ai_chat_page_shows_unavailable_when_disabled(user_client):
    res = user_client.get('/ai/')
    assert res.status_code == 200
    assert b'Asisten AI sedang tidak tersedia' in res.data


def test_ai_pages_graceful_when_services_unreachable(app, admin_client):
    # Enable AI_ENABLED and point to closed local ports; app must NEVER throw 500
    app.config['AI_ENABLED'] = True
    app.config['OLLAMA_BASE_URL'] = 'http://127.0.0.1:59991'
    app.config['QDRANT_URL'] = 'http://127.0.0.1:59992'

    res_chat = admin_client.get('/ai/')
    assert res_chat.status_code == 200
    assert b'Asisten AI sedang tidak tersedia' in res_chat.data

    res_admin = admin_client.get('/ai/admin')
    assert res_admin.status_code == 200
    assert b'UNAVAILABLE' in res_admin.data

    res_health = admin_client.get('/ai/health')
    assert res_health.status_code == 200
    health_data = res_health.get_json()
    assert health_data['services']['ollama']['healthy'] is False
    assert health_data['services']['qdrant']['healthy'] is False

    # Core document pages remain completely unaffected
    res_docs = admin_client.get('/dokumen/')
    assert res_docs.status_code == 200


def test_ai_rbac_user_denied_opaque_404(app, user_client):
    # Regular user cannot access /ai/admin -> opaque 404
    res_user_admin = user_client.get('/ai/admin')
    assert res_user_admin.status_code == 404

    # Regular user denied ai.gunakan -> opaque 404
    with app.app_context():
        u = User.query.filter_by(username='staf.it').first()
        p = Permission.query.filter_by(code='ai.gunakan').first()
        db.session.add(UserPermission(user_id=u.id, permission_id=p.id, override='deny'))
        db.session.commit()

    res_denied = user_client.get('/ai/')
    assert res_denied.status_code == 404


def test_ai_admin_settings_audit(app, admin_client):
    # Admin can update AI settings and audit log records ai.settings_changed
    res_post = admin_client.post('/ai/admin', data={
        'action': 'save_settings',
        'relevance_threshold': '0.42',
        'retention_days': '60',
        'store_query_text': 'on',
    }, follow_redirects=True)
    assert res_post.status_code == 200

    with app.app_context():
        setting = db.session.get(AISetting, 'AI_RELEVANCE_THRESHOLD')
        assert setting is not None
        assert setting.value == '0.42'
        audit = AuditLog.query.filter_by(action='ai.settings_changed').first()
        assert audit is not None


def test_single_source_of_truth_and_clearance_filtering(app):
    with app.app_context():
        admin = User.query.filter_by(username='admin').first()
        staf = User.query.filter_by(username='staf.it').first()

        cat_open = Category.query.filter_by(name='Policy').first()
        cat_restricted = Category(name='Config Network')
        db.session.add(cat_restricted)
        db.session.commit()

        # Restrict cat_restricted to admin only
        db.session.add(CategoryAccess(role='admin', category_id=cat_restricted.id))
        db.session.add(CategoryAccess(role='admin', category_id=cat_open.id))
        db.session.add(CategoryAccess(role='user', category_id=cat_open.id))
        db.session.commit()

        def make_doc(title, cat, classification='internal', ai_indexable=True, is_deleted=False):
            doc = Document(
                title=title,
                category_id=cat.id,
                created_by=admin.id,
                classification=classification,
                ai_indexable=ai_indexable,
                is_deleted=is_deleted,
            )
            db.session.add(doc)
            db.session.flush()
            ver = DocumentVersion(
                document_id=doc.id,
                version_number=1,
                file_path='dummy.txt',
                original_filename='dummy.txt',
                file_size=10,
                sha256='0' * 64,
                uploaded_by=admin.id,
            )
            db.session.add(ver)
            db.session.flush()
            doc.current_version_id = ver.id
            return doc

        d_pub = make_doc('Doc Publik', cat_open, 'publik', True, False)
        d_int = make_doc('Doc Internal', cat_open, 'internal', True, False)
        d_ter = make_doc('Doc Terbatas', cat_open, 'terbatas', True, False)
        d_rah = make_doc('Doc Rahasia', cat_open, 'rahasia', True, False)
        d_excluded = make_doc('Doc Excluded', cat_open, 'internal', False, False)
        d_deleted = make_doc('Doc Deleted', cat_open, 'internal', True, True)
        d_cat_blocked = make_doc('Doc Config', cat_restricted, 'internal', True, False)
        db.session.commit()

        # Web list accessible docs for staf (no clearance filter, only category & not deleted)
        web_ids_staf = set(get_accessible_document_ids(staf))
        assert d_pub.id in web_ids_staf
        assert d_int.id in web_ids_staf
        assert d_deleted.id not in web_ids_staf
        assert d_cat_blocked.id not in web_ids_staf

        # AI accessible docs for staf (clearance_level=1 -> only publik & internal, indexable, not deleted)
        ai_ids_staf = set(get_ai_accessible_document_ids(staf))
        assert ai_ids_staf == {d_pub.id, d_int.id}

        # Admin (clearance=3) sees all non-deleted & indexable docs, excluding d_excluded & d_deleted
        ai_ids_admin = set(get_ai_accessible_document_ids(admin))
        assert ai_ids_admin == {d_pub.id, d_int.id, d_ter.id, d_rah.id, d_cat_blocked.id}

        assert user_can_access_classification(staf, 'internal') is True
        assert user_can_access_classification(staf, 'terbatas') is False
        assert user_can_access_classification(admin, 'rahasia') is True


def test_cloud_provider_classification_guard():
    ensure_cloud_classification_allowed(['publik', 'internal'])

    with pytest.raises(ClassificationViolationError):
        ensure_cloud_classification_allowed(['internal', 'terbatas'])

    with pytest.raises(ClassificationViolationError):
        ensure_cloud_classification_allowed(['rahasia'])


def test_secret_masking():
    raw_cfg = (
        "hostname SW-BNCT-CORE\n"
        "enable secret 5 $1$abc$xyz123\n"
        "snmp-server community BNCT_RO_SECRET RO\n"
        "username admin password 0 SuperSecretPass!\n"
        "pre-shared-key: MyPskKey999\n"
        "interface GigabitEthernet1/0/24\n"
        " ip address 192.168.204.1 255.255.255.0\n"
    )
    masked = mask_secrets(raw_cfg)
    assert 'SuperSecretPass!' not in masked
    assert 'BNCT_RO_SECRET' not in masked
    assert '$1$abc$xyz123' not in masked
    assert 'MyPskKey999' not in masked
    assert '[DISEMBUNYIKAN]' in masked
    assert '192.168.204.1' in masked
    assert 'GigabitEthernet1/0/24' in masked


def test_fts5_preserves_ip_cidr_and_interface_tokens(app):
    with app.app_context():
        admin = User.query.filter_by(username='admin').first()
        cat = Category.query.first()
        doc = Document(title='Core Switch', category_id=cat.id, created_by=admin.id)
        db.session.add(doc)
        db.session.flush()
        ver = DocumentVersion(
            document_id=doc.id, version_number=1, file_path='c.cfg',
            original_filename='c.cfg', file_size=50, sha256='1' * 64, uploaded_by=admin.id
        )
        db.session.add(ver)
        db.session.flush()

        chunk = DocChunk(
            document_id=doc.id,
            version_id=ver.id,
            chunk_index=0,
            text='interface Gi1/0/24 ip address 192.168.204.10/24 vlan 204',
            text_hash='h1',
            location_type='line_range',
            line_start=1,
            line_end=5,
            section_path='Interfaces > Gi1/0/24',
            heading='Gi1/0/24',
            is_active=True,
        )
        db.session.add(chunk)
        db.session.commit()

        # Sync into FTS5
        db.session.execute(
            text("INSERT INTO doc_chunks_fts(rowid, text, heading, section_path) VALUES (:id, :t, :h, :s)"),
            {'id': chunk.id, 't': chunk.text, 'h': chunk.heading, 's': chunk.section_path},
        )
        db.session.commit()

        # Search exact IP/CIDR and interface name
        res_ip = db.session.execute(
            text('SELECT rowid FROM doc_chunks_fts WHERE doc_chunks_fts MATCH :q'),
            {'q': '"192.168.204.10/24"'},
        ).fetchall()
        assert [r[0] for r in res_ip] == [chunk.id]

        res_if = db.session.execute(
            text('SELECT rowid FROM doc_chunks_fts WHERE doc_chunks_fts MATCH :q'),
            {'q': '"Gi1/0/24"'},
        ).fetchall()
        assert [r[0] for r in res_if] == [chunk.id]


def test_ollama_provider_with_mock_transport():
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/api/tags':
            return httpx.Response(200, json={'models': [{'name': 'bge-m3:latest'}, {'name': 'qwen2.5:7b-instruct'}]})
        if request.url.path == '/api/embed':
            return httpx.Response(200, json={'embeddings': [[0.1, 0.2, 0.3]]})
        if request.url.path == '/api/chat':
            return httpx.Response(200, json={'model': 'qwen2.5:7b-instruct', 'message': {'content': 'VLAN 204 aktif [1].'}})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    provider = OllamaProvider(base_url='http://ollama:11434', transport=transport)
    health = provider.healthcheck()
    assert health.healthy is True
    assert health.status == 'ok'

    vec = provider.embed('vlan 204')
    assert vec == [0.1, 0.2, 0.3]

    resp = provider.chat([ChatMessage(role='user', content='Status VLAN?')])
    assert 'VLAN 204 aktif [1].' in resp.text
