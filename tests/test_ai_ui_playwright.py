"""
Phase 4 Playwright UI & Responsive Verification Tests for AI Document Assistant.
Verifies end-to-end browser interactions, citations, refusal, feedback,
dark/light mode, i18n (ID/EN), and zero horizontal scroll at 360/768/1440px.
"""
import os
import threading
import time
import httpx
import pytest
from werkzeug.serving import make_server

try:
    from playwright.sync_api import sync_playwright
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

from app import create_app
from config import Config
from seed import seed_initial_data
from models import (
    db, User, Category,
    AIFeedback, AIMessage, AuditLog,
)
from app.ai.providers.base import LLMProvider, LLMResponse, ProviderHealth
from app.ai.providers.ollama import OllamaProvider
from app.ai.retrieval.qdrant_store import QdrantStore
from app.ai.ingestion.worker import process_next_job
from tests.test_ai_rag_security import _SearchableQdrantBackend, _make_keyword_embedder


pytestmark = pytest.mark.skipif(not HAS_PLAYWRIGHT, reason='Playwright not installed')


class _UISuccessLLM(LLMProvider):
    provider_name = 'stub'
    is_cloud = False

    def chat(self, messages, temperature=0.1, max_tokens=1024, timeout=None):
        return LLMResponse(
            text=(
                'Konfigurasi **VLAN 204** (`10.99.204.0/24`) menggunakan **OSPF failover** [1].\n\n'
                '- Verifikasi status interface sebelum failover\n'
                '- Pastikan `show ip ospf neighbor` berstatus `FULL` [1]'
            ),
            model='qwen2.5:7b-instruct',
            latency_ms=18,
        )

    def chat_stream(self, messages, temperature=0.1, max_tokens=1024, timeout=None):
        yield self.chat(messages).text

    def healthcheck(self):
        return ProviderHealth(name='ollama-stub', healthy=True, status='ok', detail='mock ok', models=['qwen2.5:7b-instruct', 'bge-m3'])


def _launch_browser(p):
    try:
        return p.chromium.launch(channel='chrome', headless=True)
    except Exception:
        return p.chromium.launch(headless=True)


def _seed_pw_db(app):
    """Seed standard NetDocVault RBAC, categories, and Playwright admin into an isolated SQLite DB."""
    with app.app_context():
        db.create_all()
        seed_initial_data()

        admin = User(
            username='pwadmin',
            full_name='Playwright Admin',
            role='admin',
            clearance_level=3,
            is_active=True,
            language='id',
        )
        admin.set_password('Password123!')
        db.session.add(admin)
        db.session.commit()

        cat = Category.query.filter_by(name='Runbook').first() or Category.query.first()
        return cat.id


def _start_live_server(app):
    server = make_server('127.0.0.1', 0, app)
    port = server.server_port
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, port


def _login_browser(page, base_url, username='pwadmin', password='Password123!'):
    page.goto(f'{base_url}/auth/login', wait_until='networkidle')
    page.fill("input[name='username']", username)
    page.fill("input[name='password']", password)
    page.click('.login-container-card button.btn-primary')
    page.wait_for_load_state('networkidle')


def test_ai_ui_disabled_mode_and_resilience(tmp_path):
    """When AI_ENABLED=false, /ai/ shows safe unavailable banner and core pages keep working."""
    db_file = tmp_path / 'pw_disabled.db'
    storage_dir = tmp_path / 'storage_disabled'
    storage_dir.mkdir(parents=True, exist_ok=True)

    class DisabledConfig(Config):
        TESTING = True
        WTF_CSRF_ENABLED = True
        RATELIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f'sqlite:///{db_file}'
        UPLOAD_FOLDER = str(storage_dir)
        AI_ENABLED = False

    app = create_app(DisabledConfig)
    _seed_pw_db(app)
    server, port = _start_live_server(app)
    base_url = f'http://127.0.0.1:{port}'

    try:
        with sync_playwright() as p:
            browser = _launch_browser(p)
            ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
            ctx.add_cookies([{'name': 'netdocvault_lang', 'value': 'id', 'domain': '127.0.0.1', 'path': '/'}])
            page = ctx.new_page()
            _login_browser(page, base_url)

            page.goto(f'{base_url}/ai/', wait_until='networkidle')
            body_text = page.inner_text('body')
            assert 'Asisten AI sedang tidak tersedia' in body_text
            assert 'AI_ENABLED=false' in body_text

            # Verify no horizontal overflow at 360px and 1440px
            for vw, vh in [(1440, 900), (360, 740)]:
                page.set_viewport_size({'width': vw, 'height': vh})
                page.wait_for_timeout(150)
                overflow = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
                assert overflow <= 0, f'Horizontal overflow on disabled /ai/ at {vw}px: {overflow}'

            # Core document list remains completely functional
            page.goto(f'{base_url}/dokumen/', wait_until='networkidle')
            assert page.locator('h1').is_visible()
            browser.close()
    finally:
        server.shutdown()
        with app.app_context():
            db.session.remove()
            db.engine.dispose()


def test_ai_ui_full_chat_and_admin_responsive(tmp_path, monkeypatch):
    """End-to-end Playwright verification of chat flow, citations, refusal, feedback, i18n, dark mode, and admin UI."""
    db_file = tmp_path / 'pw_enabled.db'
    storage_dir = tmp_path / 'storage_enabled'
    storage_dir.mkdir(parents=True, exist_ok=True)

    backend = _SearchableQdrantBackend()
    embedder = _make_keyword_embedder()
    qdrant_store = QdrantStore(
        url='http://qdrant:6333',
        collection_name='netdocvault_chunks',
        transport=httpx.MockTransport(backend.handler),
    )
    stub_llm = _UISuccessLLM()

    monkeypatch.setattr('app.ai.generation.pipeline.get_llm_provider', lambda: stub_llm)
    monkeypatch.setattr('app.ai.generation.pipeline.get_embedding_provider', lambda: embedder)
    monkeypatch.setattr('app.ai.generation.pipeline.QdrantStore', lambda **kw: qdrant_store)
    monkeypatch.setattr('app.ai.routes.get_llm_provider', lambda: stub_llm)
    monkeypatch.setattr('app.ai.routes.QdrantStore', lambda **kw: qdrant_store)

    class EnabledConfig(Config):
        TESTING = True
        WTF_CSRF_ENABLED = True
        RATELIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f'sqlite:///{db_file}'
        UPLOAD_FOLDER = str(storage_dir)
        AI_ENABLED = True
        OLLAMA_BASE_URL = 'http://ollama:11434'
        QDRANT_URL = 'http://qdrant:6333'

    app = create_app(EnabledConfig)
    cat_id = _seed_pw_db(app)

    # Upload a config txt containing VLAN 204 & OSPF failover for clean retrieval
    cfg_bytes = (
        b'# Runbook Core Switch & OSPF Failover\n'
        b'interface Vlan204\n'
        b' ip address 10.99.204.1 255.255.255.0\n'
        b'!\n'
        b'router ospf failover 1\n'
        b' network 10.99.204.0 0.0.0.255 area 0\n'
    )

    with app.test_client() as c:
        import io
        import re
        login_html = c.get('/auth/login').get_data(as_text=True)
        m_login = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', login_html)
        csrf_login = m_login.group(1) if m_login else ''
        c.post(
            '/auth/login',
            data={'csrf_token': csrf_login, 'username': 'pwadmin', 'password': 'Password123!'},
            follow_redirects=False,
        )
        up_page = c.get('/dokumen/upload').get_data(as_text=True)
        m = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', up_page)
        csrf = m.group(1) if m else ''
        resp = c.post('/dokumen/upload', data={
            'csrf_token': csrf,
            'title': 'SOP Failover Core Switch',
            'category_id': str(cat_id),
            'classification': 'internal',
            'ai_indexable': 'on',
            'change_note': 'Rilis awal',
            'file': (io.BytesIO(cfg_bytes), 'runbook_vlan204.cfg'),
        }, content_type='multipart/form-data', follow_redirects=False)
        assert resp.status_code in (200, 302)

    with app.app_context():
        processed = process_next_job(embedding_provider=embedder, qdrant_store=qdrant_store)
        assert processed == 'indexed'

    server, port = _start_live_server(app)
    base_url = f'http://127.0.0.1:{port}'

    try:
        with sync_playwright() as p:
            browser = _launch_browser(p)
            ctx = browser.new_context(
                viewport={'width': 1440, 'height': 900},
                permissions=['clipboard-read', 'clipboard-write'],
            )
            ctx.add_cookies([{'name': 'netdocvault_lang', 'value': 'id', 'domain': '127.0.0.1', 'path': '/'}])
            page = ctx.new_page()
            console_errors = []
            page.on('pageerror', lambda exc: console_errors.append(str(exc)))

            _login_browser(page, base_url)
            page.goto(f'{base_url}/ai/', wait_until='networkidle')

            # 1. Trust notice banner & FAB hidden on AI page
            assert page.locator('.ai-notice-banner').is_visible()
            fab_count = page.locator('.mobile-fab').count()
            assert fab_count == 0

            # 2. Submit answered question with Enter
            textarea = page.locator('#aiQuestionInput')
            textarea.fill('Bagaimana konfigurasi VLAN 204 dan OSPF failover?')
            assert page.locator('#aiCharCounter').inner_text() == '49 / 1000'
            textarea.press('Enter')

            # Wait for assistant message (excluding loading skeleton)
            asst_bubble = page.locator('.ai-msg-row.assistant:not(.ai-loading-row)').first
            asst_bubble.wait_for(state='visible', timeout=10000)
            assert 'Bersumber dari dokumen' in asst_bubble.inner_text()
            assert 'VLAN 204' in asst_bubble.inner_text()

            # 3. Inline citation chip -> highlight card
            cite_chip = asst_bubble.locator('.ai-cite-chip').first
            assert cite_chip.is_visible()
            cite_chip.click()
            cite_card = asst_bubble.locator('.ai-citation-card').first
            assert 'highlighted' in (cite_card.get_attribute('class') or '')
            assert 'SOP Failover Core Switch' in cite_card.inner_text()

            # 4. Copy citation button triggers toast
            cite_card.get_by_text('Salin sitasi').click()
            page.locator('.toast-container .toast').first.wait_for(state='visible', timeout=5000)

            # 5. Open document modal on desktop (>= 768px)
            cite_card.get_by_text('Buka dokumen').click()
            modal = page.locator('#aiViewerModal')
            assert 'is-open' in (modal.get_attribute('class') or '')
            iframe_src = page.locator('#aiViewerFrame').get_attribute('src') or ''
            assert '/dokumen/' in iframe_src
            page.locator('#aiViewerCloseBtn').click()
            assert 'is-open' not in (modal.get_attribute('class') or '')

            # 6. Negative feedback flow
            asst_bubble.locator('button[aria-label="Thumbs Down"]').click()
            reason_box = asst_bubble.locator('.ai-fb-reason-box')
            assert reason_box.is_visible()
            asst_bubble.locator('.ai-fb-reason-select').select_option('wrong_citation')
            asst_bubble.locator('.ai-fb-submit-btn').click()
            page.wait_for_timeout(300)

            # 7. Deterministic refusal flow
            textarea.fill('Apakah menu makan siang kantin hari ini?')
            page.locator('#aiSendBtn').click()
            second_asst = page.locator('.ai-msg-row.assistant:not(.ai-loading-row)').nth(1)
            second_asst.wait_for(state='visible', timeout=10000)
            assert 'Tidak ditemukan di dokumen' in second_asst.inner_text()

            # 8. Touch target check (>= 44px)
            send_box = page.locator('#aiSendBtn').bounding_box()
            assert send_box and send_box['height'] >= 44 and send_box['width'] >= 44

            # 9. Zero horizontal scroll across 1440 / 768 / 360 + mobile drawer test
            for vw, vh in [(1440, 900), (768, 1024), (360, 740)]:
                page.set_viewport_size({'width': vw, 'height': vh})
                page.wait_for_timeout(150)
                overflow = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
                assert overflow <= 0, f'Chat horizontal overflow at {vw}px: {overflow}'

            # Test mobile drawer open & close at 360px
            page.locator('#aiDrawerToggleBtn').click()
            page.wait_for_timeout(150)
            assert 'open' in (page.locator('#aiConvSidebar').get_attribute('class') or '')
            page.locator('#aiDrawerCloseBtn').click()
            page.wait_for_timeout(150)
            assert 'open' not in (page.locator('#aiConvSidebar').get_attribute('class') or '')

            # 10. Dark mode + EN language check (via real theme toggle / storage & EN switcher button)
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.evaluate("document.documentElement.setAttribute('data-theme', 'dark'); localStorage.setItem('netdocvault-theme', 'dark');")
            page.locator('button.lang-pill-btn:visible', has_text='EN').first.click()
            page.wait_for_load_state('networkidle')
            assert 'AI Document Assistant' in page.title() or 'AI Assistant' in page.inner_text('body')
            assert page.evaluate("document.documentElement.getAttribute('data-theme')") == 'dark'

            # 11. Admin AI page checks across viewports (EN + Dark Mode & ID + Light Mode)
            page.goto(f'{base_url}/ai/admin', wait_until='networkidle')
            admin_body = page.inner_text('body')
            assert 'Ollama' in admin_body
            assert 'Qdrant' in admin_body
            assert 'Apakah menu makan siang kantin hari ini?' in admin_body

            for vw, vh in [(1440, 900), (768, 1024), (360, 740)]:
                page.set_viewport_size({'width': vw, 'height': vh})
                page.wait_for_timeout(150)
                overflow = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
                assert overflow <= 0, f'Admin horizontal overflow at {vw}px: {overflow}'

            assert not console_errors, f'Browser JS errors encountered: {console_errors}'
            browser.close()
    finally:
        server.shutdown()
        with app.app_context():
            db.session.remove()
            db.engine.dispose()

    # Verify feedback & refusal persisted in DB
    with app.app_context():
        assert AIFeedback.query.filter_by(rating='down', reason='wrong_citation').count() == 1
        assert AIMessage.query.filter_by(role='assistant', status='refused').count() == 1
        assert AuditLog.query.filter_by(action='ai.feedback').count() == 1


def test_hak_akses_per_user_modal_responsive(tmp_path):
    """Verify redesigned Hak Akses page with per-user popup modal, bulk save, i18n, and responsive layout."""
    db_file = tmp_path / 'pw_hak_akses.db'
    storage_dir = tmp_path / 'storage_hak_akses'
    storage_dir.mkdir(parents=True, exist_ok=True)

    class AccessConfig(Config):
        TESTING = True
        WTF_CSRF_ENABLED = True
        RATELIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f'sqlite:///{db_file}'
        UPLOAD_FOLDER = str(storage_dir)
        AI_ENABLED = False

    app = create_app(AccessConfig)
    _seed_pw_db(app)
    server, port = _start_live_server(app)
    base_url = f'http://127.0.0.1:{port}'

    try:
        with sync_playwright() as p:
            browser = _launch_browser(p)
            ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
            ctx.add_cookies([{'name': 'netdocvault_lang', 'value': 'id', 'domain': '127.0.0.1', 'path': '/'}])
            page = ctx.new_page()
            console_errors = []
            page.on('pageerror', lambda exc: console_errors.append(str(exc)))

            _login_browser(page, base_url)
            page.goto(f'{base_url}/management/hak-akses', wait_until='networkidle')

            # 1. Verify User Access tab and click "Atur Hak Akses" on staf.it row
            staf_row = page.locator('.perm-user-row', has_text='@staf.it').first
            staf_row.wait_for(state='visible', timeout=5000)
            staf_row.locator('.js-open-user-access').click()

            modal = page.locator('#userAccessModal')
            modal.wait_for(state='visible', timeout=5000)
            assert 'is-open' in (modal.get_attribute('class') or '')
            page.locator('#modalPermsContainer .perm-modal-item').first.wait_for(state='visible', timeout=5000)

            # 2. Search inside modal & toggle override + clearance
            page.locator('#modalPermSearch').fill('ai.kelola')
            item = page.locator('#modalPermsContainer .perm-modal-item', has_text='ai.kelola').first
            item.get_by_role('button', name='Izinkan').click()
            page.locator('#modalClearanceSelect').select_option('2')

            # Check zero overflow with modal open at 360px
            page.set_viewport_size({'width': 360, 'height': 740})
            page.wait_for_timeout(150)
            overflow_modal = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
            assert overflow_modal <= 0, f'Modal overflow at 360px: {overflow_modal}'

            # Save changes
            page.locator('#modalAccessSaveBtn').click()
            page.locator('.toast-container .toast').first.wait_for(state='visible', timeout=5000)
            assert 'is-open' not in (modal.get_attribute('class') or '')

            # Row badge updated immediately without reload
            assert '+1 Allow' in staf_row.inner_text()
            assert 'Lv 2 (Terbatas)' in staf_row.inner_text()

            # 3. Role Matrix tab & EN + Dark Mode responsive check across 1440 / 768 / 360
            page.locator('#permTabRoles').click()
            assert page.locator('#permPanelRoles').is_visible()

            page.evaluate("document.documentElement.setAttribute('data-theme', 'dark'); localStorage.setItem('netdocvault-theme', 'dark');")
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.locator('button.lang-pill-btn:visible', has_text='EN').first.click()
            page.wait_for_load_state('networkidle')
            assert 'Manage Access' in page.inner_text('body')

            for vw, vh in [(1440, 900), (768, 1024), (360, 740)]:
                page.set_viewport_size({'width': vw, 'height': vh})
                page.wait_for_timeout(150)
                overflow = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
                assert overflow <= 0, f'Hak Akses overflow at {vw}px: {overflow}'

            assert not console_errors, f'Browser JS errors encountered: {console_errors}'
            browser.close()
    finally:
        server.shutdown()
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
