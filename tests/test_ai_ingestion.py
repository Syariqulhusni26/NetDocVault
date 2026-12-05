"""
Phase 2 Ingestion Tests for NetDocVault AI Document Assistant.
Uses synthetic dummy fixtures in tests/fixtures/ (zero real BNCT files).
"""
import io
import json
import os
import shutil
import tempfile
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import text

from models import db, User, Category, Document, DocumentVersion, DocChunk, IngestionJob, AuditLog
from app.ai.ingestion.parsers import (
    parse_pdf,
    parse_docx,
    parse_xlsx,
    parse_text_config,
    parse_vsdx,
    IngestionParseError,
)
from app.ai.ingestion.chunker import chunk_blocks, estimate_tokens
from app.ai.ingestion.parsers import ExtractedBlock
from app.ai.ingestion.worker import process_next_job, reclaim_stale_locks, MAX_ATTEMPTS
from app.ai.providers.ollama import OllamaProvider
from app.ai.retrieval.qdrant_store import QdrantStore

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), 'fixtures')


class _InMemoryQdrantBackend:
    """Deterministic in-memory Qdrant REST mock transport for integration testing."""

    def __init__(self, fail_on_upsert=False):
        self.collections = {}
        self.points = {}  # id -> {'id', 'vector', 'payload'}
        self.fail_on_upsert = fail_on_upsert
        self.upsert_calls = 0
        self.payload_updates = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        body = json.loads(request.content.decode('utf-8')) if request.content else {}

        if path == '/healthz':
            return httpx.Response(200, text='healthz check passed')

        if path.startswith('/collections/') and path.count('/') == 2:
            col = path.split('/')[2]
            if method == 'GET':
                if col not in self.collections:
                    return httpx.Response(404, json={'status': {'error': 'Not found'}})
                return httpx.Response(200, json={'result': {'points_count': len(self.points)}})
            if method == 'PUT':
                self.collections[col] = body
                return httpx.Response(200, json={'result': True})

        if path.endswith('/index') and method == 'PUT':
            return httpx.Response(200, json={'result': True})

        if path.endswith('/points') and method == 'PUT':
            self.upsert_calls += 1
            if self.fail_on_upsert:
                return httpx.Response(500, json={'status': {'error': 'Simulated Qdrant failure'}})
            for pt in body.get('points', []):
                self.points[str(pt['id'])] = pt
            return httpx.Response(200, json={'result': {'status': 'completed'}})

        if path.endswith('/points') and method == 'POST':
            ids = [str(i) for i in body.get('ids', [])]
            res = [self.points[i] for i in ids if i in self.points]
            return httpx.Response(200, json={'result': res})

        if path.endswith('/points/payload') and method == 'POST':
            self.payload_updates += 1
            payload = body.get('payload', {})
            if 'points' in body:
                for pid in body['points']:
                    if str(pid) in self.points:
                        self.points[str(pid)]['payload'].update(payload)
            elif 'filter' in body:
                must = body['filter'].get('must', [])
                for pt in self.points.values():
                    if all(pt['payload'].get(c['key']) == c['match']['value'] for c in must):
                        pt['payload'].update(payload)
            return httpx.Response(200, json={'result': {'status': 'completed'}})

        if path.endswith('/points/delete') and method == 'POST':
            if 'points' in body:
                for pid in body['points']:
                    self.points.pop(str(pid), None)
            elif 'filter' in body:
                must = body['filter'].get('must', [])
                to_del = [
                    pid for pid, pt in self.points.items()
                    if all(pt['payload'].get(c['key']) == c['match']['value'] for c in must)
                ]
                for pid in to_del:
                    self.points.pop(pid, None)
            return httpx.Response(200, json={'result': {'status': 'completed'}})

        return httpx.Response(404)


# ==============================================================================
# 1. Unit Tests: Multi-Format Parsers
# ==============================================================================

def test_parse_pdf_toc_headers_footers_and_table():
    res = parse_pdf(os.path.join(FIXTURES_DIR, 'sample_runbook.pdf'))
    assert res.extract_status == 'ok'
    assert res.page_count == 4

    all_text = '\n'.join(b.text for b in res.blocks)
    # Repeating header/footer (>60% pages) must be stripped
    assert 'CONFIDENTIAL HEADER' not in all_text
    assert 'Page Footer - Internal Lab Document Only' not in all_text

    # TOC chapter hierarchy & page numbers
    p1_blocks = [b for b in res.blocks if b.page_start == 1]
    assert any('Bab 1 Pendahuluan' in b.section_path for b in p1_blocks)
    p2_blocks = [b for b in res.blocks if b.page_start == 2]
    assert any('2.1 Konfigurasi Failover OSPF' in b.section_path for b in p2_blocks)

    # Page 3 table extracted row-by-row with repeated column headers
    p3_tables = [b for b in res.blocks if b.page_start == 3 and b.block_type == 'table']
    assert len(p3_tables) >= 1
    assert 'Perangkat: SW-LAB-01' in p3_tables[0].text
    assert 'IP Manajemen: 10.99.1.11' in p3_tables[0].text
    assert 'VLAN: 100' in p3_tables[0].text


def test_parse_pdf_encrypted_raises_clear_error():
    with pytest.raises(IngestionParseError) as exc_info:
        parse_pdf(os.path.join(FIXTURES_DIR, 'sample_encrypted.pdf'))
    assert exc_info.value.error_code == 'PDF_ENCRYPTED'


def test_parse_pdf_scan_triggers_ocr_hook():
    def fake_ocr(_png_bytes):
        return 'HASIL OCR LAB VLAN 99 SWITCH ACCESS'

    res = parse_pdf(
        os.path.join(FIXTURES_DIR, 'sample_scan.pdf'),
        ocr_min_chars=40,
        ocr_fn=fake_ocr,
    )
    assert res.extract_status == 'ok'
    assert len(res.blocks) == 1
    assert res.blocks[0].is_ocr is True
    assert 'VLAN 99' in res.blocks[0].text


def test_parse_pdf_empty_returns_no_text():
    res = parse_pdf(
        os.path.join(FIXTURES_DIR, 'sample_empty.pdf'),
        ocr_fn=lambda _b: '',
    )
    assert res.extract_status == 'no_text'
    assert res.blocks == []


def test_parse_docx_chapters_and_tables():
    res = parse_docx(os.path.join(FIXTURES_DIR, 'sample_sop.docx'))
    assert res.extract_status == 'ok'
    sec_paths = [b.section_path for b in res.blocks]
    assert any('Bab 1 Prosedur Pemeliharaan Switch' in s for s in sec_paths)
    assert any('1.1 Parameter Koneksi SSH' in s for s in sec_paths)
    table_blocks = [b for b in res.blocks if b.block_type == 'table']
    assert len(table_blocks) == 1
    assert 'Zona: Zona Lab A' in table_blocks[0].text
    assert 'Subnet: 10.99.10.0/24' in table_blocks[0].text


def test_parse_xlsx_multi_sheet_headers():
    res = parse_xlsx(os.path.join(FIXTURES_DIR, 'sample_vlan_matrix.xlsx'))
    assert res.extract_status == 'ok'
    sheets = {b.sheet_name for b in res.blocks}
    assert sheets == {'VLAN_List', 'Routing_Static'}
    vlan_blk = [b for b in res.blocks if b.sheet_name == 'VLAN_List'][0]
    assert 'VLAN_ID: 204' in vlan_blk.text
    assert 'Subnet: 10.99.204.0/24' in vlan_blk.text


def test_parse_text_config_blocks_and_line_ranges():
    res = parse_text_config(os.path.join(FIXTURES_DIR, 'sample_switch.cfg'))
    assert res.extract_status == 'ok'
    assert all(b.location_type == 'line_range' for b in res.blocks)
    headings = [b.heading for b in res.blocks]
    assert any('vlan 204' in h.lower() for h in headings)
    assert any('interface gigabitethernet1/0/24' in h.lower() for h in headings)
    assert any('router ospf 10' in h.lower() for h in headings)
    for b in res.blocks:
        assert b.line_start is not None and b.line_end >= b.line_start


def test_parse_vsdx_pages_and_warning():
    res = parse_vsdx(os.path.join(FIXTURES_DIR, 'sample_topology.vsdx'))
    assert res.extract_status == 'ok'
    assert len(res.blocks) == 2
    assert res.blocks[0].location_type == 'visio_page'
    assert res.blocks[0].section_path == 'Topologi Core Lab'
    assert 'SW-LAB-CORE-01' in res.blocks[0].text
    assert any('tidak dipahami secara visual' in w.lower() for w in res.warnings)


# ==============================================================================
# 2. Unit Tests: Chunker & Secret Masking
# ==============================================================================

def test_chunker_never_crosses_chapters_and_masks_secrets():
    blocks = [
        ExtractedBlock(
            text='Paragraf Bab 1 dengan password admin Rahasia12345!\n' + ('kata ' * 80),
            block_type='paragraph',
            heading='Bab 1',
            section_path='Bab 1',
            location_type='page',
            page_start=1,
            page_end=1,
        ),
        ExtractedBlock(
            text='Paragraf Bab 2 terpisah.\n' + ('jaringan ' * 80),
            block_type='paragraph',
            heading='Bab 2',
            section_path='Bab 2',
            location_type='page',
            page_start=2,
            page_end=2,
        ),
    ]
    chunks = chunk_blocks(blocks, target_tokens=380, max_tokens=500, overlap_tokens=50)
    assert len(chunks) == 2
    assert chunks[0].section_path == 'Bab 1'
    assert chunks[1].section_path == 'Bab 2'
    assert 'Rahasia12345!' not in chunks[0].text
    assert '[DISEMBUNYIKAN]' in chunks[0].text
    # Bab 2 must NOT carry overlap from Bab 1
    assert 'Bab 1' not in chunks[1].text


def test_chunker_splits_oversized_table_repeating_header():
    rows = [f'Port: Gi0/{i} | VLAN: {100 + i} | Deskripsi: Koneksi akses terminal dummy ke-{i}' for i in range(1, 60)]
    big_table = ExtractedBlock(
        text='[Tabel: Port | VLAN | Deskripsi]\n' + '\n'.join(rows),
        block_type='table',
        heading='2.2 Tabel Port',
        section_path='2.2 Tabel Port',
        location_type='page',
        page_start=3,
        page_end=3,
        table_header='Port | VLAN | Deskripsi',
        table_rows=rows,
    )
    chunks = chunk_blocks([big_table], target_tokens=300, max_tokens=350, overlap_tokens=50)
    assert len(chunks) >= 2
    for c in chunks:
        assert '[Tabel: Port | VLAN | Deskripsi]' in c.text
        assert c.token_count <= 360


# ==============================================================================
# 3. Integration Tests: Worker, Atomic Swap, Hash Cache, & Lifecycle Sync
# ==============================================================================

def _make_embedder(call_counter=None, fail=False):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/api/embed':
            if call_counter is not None:
                call_counter['calls'] += 1
            if fail:
                return httpx.Response(500, json={'error': 'Ollama simulated error'})
            payload = json.loads(request.content.decode('utf-8'))
            inputs = payload.get('input', [])
            return httpx.Response(200, json={'embeddings': [[0.25, 0.5, 0.75, 0.1] for _ in inputs]})
        return httpx.Response(404)

    return OllamaProvider(base_url='http://ollama:11434', transport=httpx.MockTransport(handler))


def test_upload_worker_atomic_swap_hash_cache_and_delete(app, admin_client, tmp_path):
    app.config['UPLOAD_FOLDER'] = str(tmp_path)
    app.config['AI_ENABLED'] = True

    qdrant_backend = _InMemoryQdrantBackend()
    qdrant_store = QdrantStore(url='http://qdrant:6333', transport=httpx.MockTransport(qdrant_backend.handler))
    embed_counter = {'calls': 0}
    embedder = _make_embedder(embed_counter)

    cfg_path = os.path.join(FIXTURES_DIR, 'sample_switch.cfg')
    with open(cfg_path, 'rb') as f:
        cfg_bytes = f.read()

    # 1. Upload v1
    res = admin_client.post('/dokumen/upload', data={
        'title': 'Switch Lab Config',
        'category_id': 1,
        'description': 'Dummy config',
        'file': (io.BytesIO(cfg_bytes), 'sample_switch.cfg'),
    }, follow_redirects=True)
    assert res.status_code == 200

    with app.app_context():
        doc = Document.query.filter_by(title='Switch Lab Config').first()
        assert doc is not None
        job1 = IngestionJob.query.filter_by(version_id=doc.current_version_id).first()
        assert job1 is not None and job1.status == 'queued'

        outcome = process_next_job(embedding_provider=embedder, qdrant_store=qdrant_store)
        assert outcome == 'indexed'
        assert embed_counter['calls'] >= 1

        v1_chunks = DocChunk.query.filter_by(version_id=doc.current_version_id, is_active=True).all()
        assert len(v1_chunks) >= 2
        # Secrets must be masked before storage
        full_stored = '\n'.join(c.text for c in v1_chunks)
        assert 'hashsecret999' not in full_stored
        assert 'LAB_SECRET_RO' not in full_stored
        assert '[DISEMBUNYIKAN]' in full_stored
        assert len(qdrant_backend.points) == len(v1_chunks)
        assert all(pt['payload']['is_active'] is True for pt in qdrant_backend.points.values())

        # FTS5 contains active chunks
        fts_hits = db.session.execute(
            text("SELECT rowid FROM doc_chunks_fts WHERE doc_chunks_fts MATCH '\"10.99.204.2\"'")
        ).fetchall()
        assert len(fts_hits) == 1
        v1_id = doc.current_version_id
        doc_pid = doc.public_id

    # 2. Update to v2 with modified content -> atomic swap replaces v1 with v2
    cfg_v2 = cfg_bytes + b'\nvlan 305\n name NEW_LAB_VLAN_305\n'
    res_up = admin_client.post(f'/dokumen/{doc_pid}/update-version', data={
        'change_note': 'Tambah VLAN 305',
        'file': (io.BytesIO(cfg_v2), 'sample_switch_v2.cfg'),
    }, follow_redirects=True)
    assert res_up.status_code == 200

    with app.app_context():
        outcome2 = process_next_job(embedding_provider=embedder, qdrant_store=qdrant_store)
        assert outcome2 == 'indexed'
        doc = Document.query.filter_by(public_id=doc_pid).first()
        assert doc.current_version_id != v1_id

        # v1 chunks MUST now be inactive; v2 active
        assert DocChunk.query.filter_by(version_id=v1_id, is_active=True).count() == 0
        v2_chunks = DocChunk.query.filter_by(version_id=doc.current_version_id, is_active=True).all()
        assert len(v2_chunks) >= 2
        assert len(qdrant_backend.points) == len(v2_chunks)
        assert all(pt['payload']['version_id'] == doc.current_version_id for pt in qdrant_backend.points.values())

    # 3. Rollback to v1 -> creates v3 with EXACT same content as v1 -> hash cache reuses vectors?
    # Note: v1 points were deleted from Qdrant on swap to v2; uploading identical v4 to active v3 reuses v3's vectors!
    calls_before_v3 = embed_counter['calls']
    res_v3 = admin_client.post(f'/dokumen/{doc_pid}/update-version', data={
        'change_note': 'Re-upload identical v2 bytes for cache check',
        'file': (io.BytesIO(cfg_v2), 'sample_switch_v3.cfg'),
    }, follow_redirects=True)
    assert res_v3.status_code == 200

    with app.app_context():
        outcome3 = process_next_job(embedding_provider=embedder, qdrant_store=qdrant_store)
        assert outcome3 == 'indexed'
        # Zero new calls to Ollama /api/embed because all text_hash vectors existed in Qdrant!
        assert embed_counter['calls'] == calls_before_v3

    # 4. Atomic protection: if Qdrant upsert fails on v4, active v3 chunks MUST remain active
    qdrant_fail_backend = _InMemoryQdrantBackend(fail_on_upsert=True)
    qdrant_fail_store = QdrantStore(url='http://qdrant:6333', transport=httpx.MockTransport(qdrant_fail_backend.handler))
    res_v4 = admin_client.post(f'/dokumen/{doc_pid}/update-version', data={
        'change_note': 'Versi gagal Qdrant',
        'file': (io.BytesIO(cfg_v2 + b'\n! extra comment\n'), 'sample_switch_v4.cfg'),
    }, follow_redirects=True)
    assert res_v4.status_code == 200

    with app.app_context():
        doc = Document.query.filter_by(public_id=doc_pid).first()
        active_before_fail = DocChunk.query.filter_by(document_id=doc.id, is_active=True).count()
        assert active_before_fail >= 2

        outcome4 = process_next_job(embedding_provider=embedder, qdrant_store=qdrant_fail_store)
        assert outcome4 == 'retry_queued'
        # Prior active chunks remain intact!
        assert DocChunk.query.filter_by(document_id=doc.id, is_active=True).count() == active_before_fail

    # 5. Soft delete deactivates all chunks immediately
    res_del = admin_client.post(f'/dokumen/{doc_pid}/delete', follow_redirects=True)
    assert res_del.status_code == 200
    with app.app_context():
        doc = Document.query.filter_by(public_id=doc_pid).first()
        assert doc.is_deleted is True
        assert DocChunk.query.filter_by(document_id=doc.id, is_active=True).count() == 0


def test_metadata_toggle_and_retry_and_stale_lock_recovery(app, admin_client, tmp_path):
    app.config['UPLOAD_FOLDER'] = str(tmp_path)
    app.config['AI_ENABLED'] = False  # Even with AI_ENABLED=False, enqueue & UI must not crash

    with open(os.path.join(FIXTURES_DIR, 'sample_sop.docx'), 'rb') as f:
        docx_bytes = f.read()

    res = admin_client.post('/dokumen/upload', data={
        'title': 'SOP Lab Maintenance',
        'category_id': 1,
        'file': (io.BytesIO(docx_bytes), 'sample_sop.docx'),
    }, follow_redirects=True)
    assert res.status_code == 200

    with app.app_context():
        doc = Document.query.filter_by(title='SOP Lab Maintenance').first()
        doc_pid = doc.public_id

        # Simulate failed job after MAX_ATTEMPTS using failing embedder
        fail_embedder = _make_embedder(fail=True)
        qdrant_backend = _InMemoryQdrantBackend()
        qdrant_store = QdrantStore(url='http://qdrant:6333', transport=httpx.MockTransport(qdrant_backend.handler))

        for expected_attempt in range(1, MAX_ATTEMPTS + 1):
            out = process_next_job(embedding_provider=fail_embedder, qdrant_store=qdrant_store)
            expected_out = 'retry_queued' if expected_attempt < MAX_ATTEMPTS else 'failed'
            assert out == expected_out

        job = IngestionJob.query.filter_by(version_id=doc.current_version_id).first()
        assert job.status == 'failed'
        assert job.attempts == MAX_ATTEMPTS
        assert job.error_code == 'PROVIDER_ERROR'
        job_id = job.id

    # Admin clicks Retry ("Coba Lagi") on /ai/admin
    res_retry = admin_client.post('/ai/admin', data={
        'action': 'retry_job',
        'job_id': job_id,
    }, follow_redirects=True)
    assert res_retry.status_code == 200

    with app.app_context():
        job = db.session.get(IngestionJob, job_id)
        assert job.status == 'queued'
        assert job.attempts == 0

        # Simulate stale worker lock -> reclaim_stale_locks recovers it
        job.status = 'processing'
        job.locked_by = 'dead-worker'
        job.locked_at = datetime.now(timezone.utc) - timedelta(minutes=30)
        db.session.commit()

        reclaimed = reclaim_stale_locks(stale_sec=600)
        assert reclaimed == 1
        job = db.session.get(IngestionJob, job_id)
        assert job.status == 'queued'
        assert job.locked_by is None

    # Admin changes classification & toggles ai_indexable off via Detail UI
    res_meta = admin_client.post(f'/dokumen/{doc_pid}/ai-settings', data={
        'classification': 'terbatas',
        # omit ai_indexable -> False
    }, follow_redirects=True)
    assert res_meta.status_code == 200

    with app.app_context():
        doc = Document.query.filter_by(public_id=doc_pid).first()
        assert doc.classification == 'terbatas'
        assert doc.ai_indexable is False
        assert AuditLog.query.filter_by(action='ai.settings_changed', document_id=doc.id).first() is not None


def test_chunker_merges_adjacent_small_config_blocks():
    vlan_blocks = [
        ExtractedBlock(
            text=f'vlan {vid}\n name VLAN_{vid}\n!',
            block_type='config',
            heading=f'vlan {vid}',
            section_path=f'vlan {vid}',
            location_type='line_range',
            line_start=i * 3 + 1,
            line_end=i * 3 + 3,
        )
        for i, vid in enumerate([2, 7, 10, 20, 30, 40])
    ]
    chunks = chunk_blocks(vlan_blocks, target_tokens=420, max_tokens=500, overlap_tokens=50)
    assert len(chunks) == 1
    assert 'vlan 2' in chunks[0].text
    assert 'vlan 40' in chunks[0].text
    assert chunks[0].line_start == 1
    assert chunks[0].line_end == 18
    assert chunks[0].section_path == 'vlan 2 .. vlan 40'


def test_reclaim_stale_locks_handles_iso_t_format_and_atomic_sqlite_claim(app):
    import uuid
    with app.app_context():
        cat = Category.query.first()
        admin = User.query.filter_by(username='admin').first()
        doc = Document(
            public_id=uuid.uuid4().hex,
            title='Stale Lock Iso Doc',
            category_id=cat.id,
            created_by=admin.id,
        )
        db.session.add(doc)
        db.session.flush()
        ver = DocumentVersion(
            public_id=uuid.uuid4().hex,
            document_id=doc.id,
            version_number=1,
            original_filename='stale.txt',
            file_path='stale.txt',
            file_size=10,
            sha256='0' * 64,
            uploaded_by=admin.id,
        )
        db.session.add(ver)
        db.session.flush()
        doc.current_version_id = ver.id
        job = IngestionJob(document_id=doc.id, version_id=ver.id, status='processing', locked_by='dead:1')
        db.session.add(job)
        db.session.commit()

        # Simulate legacy ISO timestamp containing 'T' written on same day 20 minutes ago
        stale_iso = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
        db.session.execute(
            db.text("UPDATE ingestion_jobs SET locked_at = :ts WHERE id = :jid"),
            {'ts': stale_iso, 'jid': job.id},
        )
        db.session.commit()

        assert reclaim_stale_locks(stale_sec=600) == 1
        refreshed = db.session.get(IngestionJob, job.id)
        assert refreshed.status == 'queued'
        assert refreshed.locked_by is None
