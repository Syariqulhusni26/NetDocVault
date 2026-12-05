import os
import pytest
from app import create_app
from models import db, User, Category, Document, DocumentVersion, Permission, RolePermission
from config import Config


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False


@pytest.fixture
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()

        # Seed admin
        admin = User(
            username='admin',
            full_name='System Admin',
            role='admin',
            is_active=True,
            clearance_level=3,
        )
        admin.set_password('AdminBNCT!2026')
        db.session.add(admin)

        # Seed standard user
        user = User(
            username='staf.it',
            full_name='Staf IT',
            role='user',
            is_active=True
        )
        user.set_password('StafBNCT!2026')
        db.session.add(user)

        # Seed categories
        cat = Category(name='Policy')
        db.session.add(cat)

        # Seed permissions
        perms = [
            ('view_dashboard', 'Lihat Dashboard'),
            ('view_documents', 'Lihat Dokumen'),
            ('upload_document', 'Upload Dokumen'),
            ('update_version', 'Update Versi'),
            ('download_document', 'Download Dokumen'),
            ('diff_view', 'Lihat Diff'),
            ('rollback_version', 'Rollback Versi'),
            ('delete_document', 'Hapus Dokumen'),
            ('view_audit_log', 'Lihat Audit Log'),
            ('manage_users', 'Kelola Pengguna'),
            ('manage_categories', 'Kelola Kategori'),
            ('manage_permissions', 'Kelola Hak Akses'),
            ('export_audit_log', 'Ekspor Audit Log'),
            ('ai.gunakan', 'Gunakan Asisten AI'),
            ('ai.lihat_riwayat_sendiri', 'Lihat Riwayat AI Sendiri'),
            ('ai.kelola', 'Kelola Asisten AI'),
            ('ai.lihat_semua_riwayat', 'Lihat Semua Riwayat AI'),
        ]
        for code, name in perms:
            p = Permission(code=code, name=name)
            db.session.add(p)

        db.session.commit()

        # Role permissions
        for p in Permission.query.all():
            db.session.add(RolePermission(role='admin', permission_id=p.id))
            if p.code in [
                'view_dashboard', 'view_documents', 'upload_document',
                'update_version', 'download_document', 'diff_view',
                'ai.gunakan', 'ai.lihat_riwayat_sendiri',
            ]:
                db.session.add(RolePermission(role='user', permission_id=p.id))

        db.session.commit()

        yield app
        db.session.remove()
        if db.engine.dialect.name == 'sqlite':
            with db.engine.begin() as conn:
                conn.execute(db.text('PRAGMA foreign_keys=OFF'))
                conn.execute(db.text('DROP TABLE IF EXISTS doc_chunks_fts'))
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def admin_client(app, client):
    client.post('/auth/login', data={'username': 'admin', 'password': 'AdminBNCT!2026'}, follow_redirects=True)
    return client


@pytest.fixture
def user_client(app, client):
    client.post('/auth/login', data={'username': 'staf.it', 'password': 'StafBNCT!2026'}, follow_redirects=True)
    return client
