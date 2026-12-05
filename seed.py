"""
NetDocVault - Database Initialization & Seed Script
PT Belawan New Container Terminal (BNCT)

Seeds initial administrative accounts, operational roles, standard categories,
and the complete RBAC permissions matrix for fresh deployments.
"""
import os
import sys
import logging
from werkzeug.security import generate_password_hash

logger = logging.getLogger('netdocvault.seed')
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')

# Default RBAC Permissions Definition
PERMISSIONS = [
    # General / Core Actions
    ('view_dashboard', 'Lihat Dashboard', 'dokumen'),
    ('view_documents', 'Lihat Dokumen', 'dokumen'),
    ('upload_document', 'Upload Dokumen', 'dokumen'),
    ('update_version', 'Update Versi', 'dokumen'),
    ('download_document', 'Download Dokumen', 'dokumen'),
    ('diff_view', 'Lihat Diff Versi', 'dokumen'),
    ('rollback_version', 'Rollback Versi', 'dokumen'),
    ('delete_document', 'Hapus Dokumen', 'dokumen'),
    ('view_audit_log', 'Lihat Audit Log', 'admin'),
    ('manage_users', 'Kelola Pengguna', 'admin'),
    ('manage_categories', 'Kelola Kategori', 'admin'),
    ('manage_permissions', 'Kelola Hak Akses', 'admin'),
    ('export_audit_log', 'Ekspor Data Audit', 'admin'),
    ('bypass_category_restrictions', 'Akses Semua Kategori', 'admin'),
    
    # Granular Action Aliases
    ('dokumen.lihat', 'Lihat Dokumen', 'dokumen'),
    ('dokumen.upload', 'Upload Dokumen', 'dokumen'),
    ('dokumen.update_versi', 'Update Versi', 'dokumen'),
    ('dokumen.download', 'Download Dokumen', 'dokumen'),
    ('dokumen.lihat_diff', 'Lihat Diff', 'dokumen'),
    ('dokumen.lihat_riwayat', 'Lihat Riwayat Versi', 'dokumen'),
    ('dokumen.hapus', 'Hapus Dokumen', 'dokumen'),
    ('dokumen.rollback', 'Rollback Versi', 'dokumen'),
    ('dashboard.lihat', 'Lihat Dashboard', 'dashboard'),
    ('dashboard.lihat_statistik_lengkap', 'Lihat Statistik Lengkap', 'dashboard'),
    ('audit.lihat', 'Lihat Audit Log', 'audit'),
    ('user.kelola', 'Kelola Pengguna', 'admin'),
    ('kategori.kelola', 'Kelola Kategori', 'admin'),
    ('profil.ubah', 'Ubah Profil', 'profil'),
    # AI Document Assistant (RAG) Permissions
    ('ai.gunakan', 'Gunakan Asisten AI', 'ai'),
    ('ai.lihat_riwayat_sendiri', 'Lihat Riwayat AI Sendiri', 'ai'),
    ('ai.kelola', 'Kelola Asisten AI', 'ai'),
    ('ai.lihat_semua_riwayat', 'Lihat Semua Riwayat AI', 'ai'),
]

# Standard User Operational Permissions
USER_PERMS = {
    'view_dashboard', 'dashboard.lihat',
    'view_documents', 'dokumen.lihat', 'dokumen.lihat_riwayat',
    'upload_document', 'dokumen.upload',
    'update_version', 'dokumen.update_versi',
    'download_document', 'dokumen.download',
    'diff_view', 'dokumen.lihat_diff',
    'ai.gunakan', 'ai.lihat_riwayat_sendiri',
}

# Standard Categories
DEFAULT_CATEGORIES = [
    'Policy',
    'Runbook',
    'Config Network',
    'SOP',
    'Lainnya'
]


def seed_initial_data():
    """Populate default system data if not already present."""
    from models import db, User, Category, Permission, RolePermission

    created_items = []

    # 1. Seed Permissions
    existing_perms = {p.code: p for p in Permission.query.all()}
    for code, name, cat in PERMISSIONS:
        if code not in existing_perms:
            p = Permission(code=code, name=name, category=cat)
            db.session.add(p)
            existing_perms[code] = p
            created_items.append(f'Permission: {code}')
    db.session.commit()

    # 2. Seed Role Permissions
    # Refresh permission lookup
    perm_lookup = {p.code: p.id for p in Permission.query.all()}
    existing_role_perms = {(rp.role, rp.permission_id) for rp in RolePermission.query.all()}

    # Admin gets all permissions
    for code, p_id in perm_lookup.items():
        if ('admin', p_id) not in existing_role_perms:
            rp = RolePermission(role='admin', permission_id=p_id)
            db.session.add(rp)
            existing_role_perms.add(('admin', p_id))
            created_items.append(f'RolePerm: admin -> {code}')

    # User gets operational permissions
    for code in USER_PERMS:
        p_id = perm_lookup.get(code)
        if p_id and ('user', p_id) not in existing_role_perms:
            rp = RolePermission(role='user', permission_id=p_id)
            db.session.add(rp)
            existing_role_perms.add(('user', p_id))
            created_items.append(f'RolePerm: user -> {code}')

    db.session.commit()

    # 3. Seed Categories
    existing_cats = {c.name for c in Category.query.all()}
    for cat_name in DEFAULT_CATEGORIES:
        if cat_name not in existing_cats:
            cat = Category(name=cat_name)
            db.session.add(cat)
            created_items.append(f'Category: {cat_name}')
    db.session.commit()

    # 4. Seed Default Admin User
    admin = User.query.filter_by(username='admin').first()
    if not admin:
        admin_pass = os.environ.get('INITIAL_ADMIN_PASSWORD', 'AdminBNCT!2026')
        admin = User(
            username='admin',
            full_name='System Administrator',
            role='admin',
            is_active=True,
            language='id',
            clearance_level=3,
        )
        admin.set_password(admin_pass)
        db.session.add(admin)
        created_items.append('User: admin')

    # 5. Seed Default Staff User
    staf = User.query.filter_by(username='staf.it').first()
    if not staf:
        staf_pass = os.environ.get('INITIAL_USER_PASSWORD', 'StafBNCT!2026')
        staf = User(
            username='staf.it',
            full_name='Staf IT Operasional',
            role='user',
            is_active=True,
            must_change_password=True,
            language='id'
        )
        staf.set_password(staf_pass)
        db.session.add(staf)
        created_items.append('User: staf.it')

    db.session.commit()

    if created_items:
        logger.info(f"Database seeded successfully with {len(created_items)} items.")
    else:
        logger.info("Database already initialized. No new items seeded.")

    return created_items


if __name__ == '__main__':
    from app import create_app
    app = create_app()
    with app.app_context():
        print("Initializing NetDocVault database seeding...")
        results = seed_initial_data()
        print(f"Seeding completed. {len(results)} items created/verified.")
