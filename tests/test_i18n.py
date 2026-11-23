# -*- coding: utf-8 -*-
"""
Comprehensive automated tests for Bilingual (i18n) support in NetDocVault (BNCT).
Covers:
- Default language behavior ('id')
- Language switching via POST /set-language and API /api/set-language
- Cookie 'netdocvault_lang' persistence and user.language DB sync
- Open-redirect protection
- Invalid language code rejection (400)
- Template rendering in ID vs EN
- Plural forms (ngettext)
- Localized audit action & category translation
- Localization utility helpers (time_ago, format_filesize, format_number, get_js_translations)
"""
import pytest
from flask import session, url_for
from models import db, User, AuditLog
from services.i18n import (
    translate_action,
    translate_category,
    translate_permission_name,
    translate_permission_desc,
    format_filesize,
    format_number,
    time_ago,
    get_js_translations,
)
from datetime import datetime, timedelta, timezone


def test_default_locale_is_indonesian(client):
    """Verify that by default, unauthenticated responses render in Indonesian."""
    response = client.get('/auth/login')
    assert response.status_code == 200
    html = response.data.decode('utf-8')
    assert 'lang="id"' in html
    assert 'Masuk ke Vault' in html
    assert 'Sistem Dokumentasi Internal Terenkripsi' in html


def test_switch_language_via_cookie(client):
    """Verify that setting the language cookie switches the interface to English."""
    client.set_cookie('netdocvault_lang', 'en')
    response = client.get('/auth/login')
    assert response.status_code == 200
    html = response.data.decode('utf-8')
    assert 'lang="en"' in html
    assert 'Sign In to Vault' in html
    assert 'Encrypted Internal Documentation System' in html


def test_post_set_language_success(client):
    """Verify POST /set-language sets cookie and redirects safely."""
    response = client.post(
        '/set-language',
        data={'language': 'en', 'next': '/auth/login'},
        follow_redirects=False
    )
    assert response.status_code == 302
    assert response.headers['Location'] == '/auth/login'
    # Check Set-Cookie header contains netdocvault_lang=en
    set_cookie = response.headers.get('Set-Cookie', '')
    assert 'netdocvault_lang=en' in set_cookie


def test_post_set_language_open_redirect_protection(client):
    """Verify open-redirect attempts are sanitized to url_for('documents.dashboard')."""
    response = client.post(
        '/set-language',
        data={'language': 'en', 'next': 'https://evil.com/phishing'},
        follow_redirects=False
    )
    assert response.status_code == 302
    assert 'evil.com' not in response.headers['Location']
    assert response.headers['Location'] == '/dokumen/dashboard'


def test_post_set_language_invalid_code(client):
    """Verify invalid language code returns 400 Bad Request."""
    response = client.post(
        '/set-language',
        data={'language': 'fr', 'next': '/'},
        follow_redirects=False
    )
    assert response.status_code == 400


def test_api_set_language(client):
    """Verify JSON API /api/set-language works for async switcher."""
    response = client.post(
        '/api/set-language',
        json={'language': 'en'}
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data['success'] is True
    assert data['language'] == 'en'
    assert 'netdocvault_lang=en' in response.headers.get('Set-Cookie', '')


def test_authenticated_user_language_persistence(admin_client, app):
    """Verify logged-in user switching language updates both DB and user preference."""
    # Change language to EN
    res = admin_client.post(
        '/set-language',
        data={'language': 'en', 'next': '/dokumen/dashboard'},
        follow_redirects=False
    )
    assert res.status_code == 302

    admin = User.query.filter_by(username='admin').first()
    assert admin.language == 'en'

    # Now request dashboard; should be rendered in EN
    dash_res = admin_client.get('/dokumen/dashboard')
    assert dash_res.status_code == 200
    dash_html = dash_res.data.decode('utf-8')
    assert 'lang="en"' in dash_html
    assert 'Total Documents' in dash_html
    assert 'Document Freshness' in dash_html
    assert 'Update Activity' in dash_html

    # Change back to ID
    res_id = admin_client.post(
        '/set-language',
        data={'language': 'id', 'next': '/dokumen/dashboard'},
        follow_redirects=False
    )
    assert res_id.status_code == 302

    admin = User.query.filter_by(username='admin').first()
    assert admin.language == 'id'

    dash_res_id = admin_client.get('/dokumen/dashboard')
    dash_html_id = dash_res_id.data.decode('utf-8')
    assert 'lang="id"' in dash_html_id
    assert 'Total Dokumen' in dash_html_id
    assert 'Kesehatan Dokumen' in dash_html_id


def test_translate_action_helper():
    """Verify audit log action code translation for ID and EN."""
    assert translate_action('upload', 'id') == 'Upload Dokumen'
    assert translate_action('upload', 'en') == 'Upload Document'

    assert translate_action('login', 'id') == 'Login'
    assert translate_action('login', 'en') == 'Sign In'

    assert translate_action('rollback', 'id') == 'Rollback Versi'
    assert translate_action('rollback', 'en') == 'Rollback Version'

    assert translate_action('delete', 'id') == 'Hapus Dokumen'
    assert translate_action('delete', 'en') == 'Delete Document'

    assert translate_action('user_change', 'id') == 'Perubahan Pengguna'
    assert translate_action('user_change', 'en') == 'User Modification'

    # Unknown action should return the code safely formatted
    assert translate_action('custom_action', 'en') == 'Custom Action'


def test_translate_category_helper():
    """Verify default categories are translated while custom categories remain untouched."""
    # Default categories
    assert translate_category('Policy', 'id') == 'Kebijakan (Policy)'
    assert translate_category('Policy', 'en') == 'Policy'

    assert translate_category('Config Network', 'id') == 'Konfigurasi Jaringan'
    assert translate_category('Config Network', 'en') == 'Network Configuration'

    assert translate_category('SOP', 'id') == 'Prosedur Operasional (SOP)'
    assert translate_category('SOP', 'en') == 'SOP (Standard Operating Procedure)'

    assert translate_category('Runbook', 'id') == 'Runbook'
    assert translate_category('Runbook', 'en') == 'Runbook'

    assert translate_category('Lainnya', 'id') == 'Lainnya'
    assert translate_category('Lainnya', 'en') == 'Other'

    # Custom category (must NOT be translated)
    custom_cat = 'Switch Core Lantai 3 BNCT'
    assert translate_category(custom_cat, 'id') == custom_cat
    assert translate_category(custom_cat, 'en') == custom_cat


def test_translate_permission_helpers():
    """Verify permission names and descriptions translation."""
    assert translate_permission_name('view_dashboard', lang='id') == 'Lihat Dashboard'
    assert translate_permission_name('view_dashboard', lang='en') == 'View Dashboard'

    assert 'Akses' in translate_permission_desc('view_dashboard', lang='id')
    assert 'Access' in translate_permission_desc('view_dashboard', lang='en')


def test_format_filesize_helper():
    """Verify file size formatting in ID and EN."""
    size_bytes = 1048576  # 1 MB
    assert format_filesize(size_bytes, 'id') == '1,0 MB'
    assert format_filesize(size_bytes, 'en') == '1.0 MB'

    size_small = 500
    assert 'B' in format_filesize(size_small, 'id')
    assert 'B' in format_filesize(size_small, 'en')


def test_format_number_helper():
    """Verify number formatting with thousand separators in ID and EN."""
    num = 1250000
    assert format_number(num, 'id') == '1.250.000'
    assert format_number(num, 'en') == '1,250,000'


def test_time_ago_helper():
    """Verify relative time formatting in ID and EN."""
    now = datetime.now(timezone.utc)

    just_now = now - timedelta(seconds=20)
    assert time_ago(just_now, 'id') == 'baru saja'
    assert time_ago(just_now, 'en') == 'just now'

    two_mins = now - timedelta(minutes=2)
    assert time_ago(two_mins, 'id') == '2 menit lalu'
    assert time_ago(two_mins, 'en') == '2 minutes ago'

    three_hours = now - timedelta(hours=3)
    assert time_ago(three_hours, 'id') == '3 jam lalu'
    assert time_ago(three_hours, 'en') == '3 hours ago'

    four_days = now - timedelta(days=4)
    assert time_ago(four_days, 'id') == '4 hari lalu'
    assert time_ago(four_days, 'en') == '4 days ago'


def test_get_js_translations_structure():
    """Verify client-side translation payload contains expected keys and languages."""
    js_id = get_js_translations('id')
    assert 'common.save' in js_id
    assert js_id['common.save'] == 'Simpan'
    assert js_id['common.cancel'] == 'Batal'

    js_en = get_js_translations('en')
    assert 'common.save' in js_en
    assert js_en['common.save'] == 'Save'
    assert js_en['common.cancel'] == 'Cancel'


def test_ngettext_rendered_templates(admin_client):
    """Verify ngettext plurals render properly in templates in both ID and EN."""
    # ID: categories page (/management/kategori)
    admin_client.set_cookie('netdocvault_lang', 'id')
    res_id = admin_client.get('/management/kategori')
    assert res_id.status_code == 200
    html_id = res_id.data.decode('utf-8')
    assert 'dokumen' in html_id

    # EN: categories page
    admin_client.set_cookie('netdocvault_lang', 'en')
    res_en = admin_client.get('/management/kategori')
    assert res_en.status_code == 200
    html_en = res_en.data.decode('utf-8')
    assert 'document' in html_en or 'documents' in html_en
