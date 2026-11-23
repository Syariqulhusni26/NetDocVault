import os
import uuid
from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()
login_manager = LoginManager()


def generate_uuid():
    return uuid.uuid4().hex


def utc_now():
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), unique=True, nullable=False, default=generate_uuid, index=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    full_name = db.Column(db.String(150), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='user')  # 'admin' or 'user'
    is_active = db.Column(db.Boolean, default=True)
    must_change_password = db.Column(db.Boolean, default=False)
    avatar_path = db.Column(db.String(255), nullable=True)
    theme_preference = db.Column(db.String(10), default='system')  # 'system', 'light', 'dark'
    language = db.Column(db.String(10), default='id', nullable=False, server_default='id')  # 'id', 'en'
    created_at = db.Column(db.DateTime, default=utc_now)

    documents = db.relationship('Document', backref='creator', lazy='dynamic',
                                foreign_keys='Document.created_by')
    audit_logs = db.relationship('AuditLog', backref='user', lazy='dynamic')
    user_permissions = db.relationship('UserPermission', backref='user', lazy='dynamic',
                                       cascade='all, delete-orphan')
    category_accesses = db.relationship('CategoryAccess', backref='user', lazy='dynamic',
                                        cascade='all, delete-orphan')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self):
        return self.role == 'admin'

    @property
    def avatar_url(self):
        if self.avatar_path:
            return f'/storage/avatars/{self.avatar_path}'
        return None

    def has_permission(self, perm_code):
        """Check if user has a specific permission code, supporting code aliases."""
        alias_map = {
            'view_dashboard': ['dashboard.lihat', 'dashboard.lihat_statistik_lengkap', 'view_dashboard'],
            'dashboard.lihat': ['dashboard.lihat', 'view_dashboard'],
            'dashboard.lihat_statistik_lengkap': ['dashboard.lihat_statistik_lengkap', 'view_dashboard'],
            'view_documents': ['dokumen.lihat', 'view_documents'],
            'dokumen.lihat': ['dokumen.lihat', 'view_documents'],
            'dokumen.lihat_riwayat': ['dokumen.lihat_riwayat', 'dokumen.lihat', 'view_documents'],
            'upload_document': ['dokumen.upload', 'upload_document'],
            'dokumen.upload': ['dokumen.upload', 'upload_document'],
            'update_version': ['dokumen.update_versi', 'update_version'],
            'dokumen.update_versi': ['dokumen.update_versi', 'update_version'],
            'download_document': ['dokumen.download', 'download_document'],
            'dokumen.download': ['dokumen.download', 'download_document'],
            'diff_view': ['dokumen.lihat_diff', 'diff_view'],
            'dokumen.lihat_diff': ['dokumen.lihat_diff', 'diff_view'],
            'rollback_version': ['dokumen.rollback', 'rollback_version'],
            'dokumen.rollback': ['dokumen.rollback', 'rollback_version'],
            'delete_document': ['dokumen.hapus', 'delete_document'],
            'dokumen.hapus': ['dokumen.hapus', 'delete_document'],
            'view_audit_log': ['audit.lihat', 'view_audit_log'],
            'audit.lihat': ['audit.lihat', 'view_audit_log'],
            'manage_users': ['user.kelola', 'manage_users'],
            'user.kelola': ['user.kelola', 'manage_users'],
            'manage_categories': ['kategori.kelola', 'manage_categories'],
            'kategori.kelola': ['kategori.kelola', 'manage_categories'],
            'manage_permissions': ['manage_permissions', 'user.kelola'],
            'profil.ubah': ['profil.ubah'],
            'export_audit_log': ['export_audit_log', 'audit.lihat', 'view_audit_log'],
            'bypass_category_restrictions': ['bypass_category_restrictions']
        }

        codes_to_check = alias_map.get(perm_code, [perm_code])

        # 1. Check user-level override first
        for code in codes_to_check:
            override = UserPermission.query.filter_by(
                user_id=self.id
            ).join(Permission).filter(Permission.code == code).first()

            if override:
                return override.override == 'allow'

        # 2. Check role permission
        for code in codes_to_check:
            role_perm = RolePermission.query.filter_by(
                role=self.role
            ).join(Permission).filter(Permission.code == code).first()

            if role_perm:
                return True

        # Admins have all permissions by default unless explicitly denied
        if self.role == 'admin':
            return True

        return False

    def can_access_category(self, category_id):
        """Check if user can view/manage documents in a specific category."""
        if self.has_permission('bypass_category_restrictions') or self.role == 'admin':
            return True

        total_restrictions = CategoryAccess.query.count()
        if total_restrictions == 0:
            return True  # Open access by default if none configured

        user_access = CategoryAccess.query.filter_by(
            category_id=category_id, user_id=self.id
        ).first()
        if user_access:
            return True

        role_access = CategoryAccess.query.filter_by(
            category_id=category_id, role=self.role
        ).first()
        if role_access:
            return True

        return False

    def __repr__(self):
        return f'<User {self.username}>'


class Category(db.Model):
    __tablename__ = 'categories'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)

    documents = db.relationship('Document', backref='category', lazy='dynamic')
    access_rules = db.relationship('CategoryAccess', backref='category', lazy='dynamic',
                                   cascade='all, delete-orphan')

    def __repr__(self):
        return f'<Category {self.name}>'


class Document(db.Model):
    __tablename__ = 'documents'

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), unique=True, nullable=False, default=generate_uuid, index=True)
    title = db.Column(db.String(255), nullable=False, index=True)
    description = db.Column(db.Text, default='')
    category_id = db.Column(db.Integer, db.ForeignKey('categories.id'), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now)
    current_version_id = db.Column(db.Integer, db.ForeignKey('document_versions.id'), nullable=True)
    is_deleted = db.Column(db.Boolean, default=False)

    versions = db.relationship('DocumentVersion', backref='document', lazy='dynamic',
                                foreign_keys='DocumentVersion.document_id',
                                order_by='DocumentVersion.version_number.desc()')
    current_version = db.relationship('DocumentVersion',
                                      foreign_keys=[current_version_id],
                                      post_update=True)

    @property
    def latest_version(self):
        return self.versions.order_by(DocumentVersion.version_number.desc()).first()

    @property
    def version_count(self):
        return self.versions.count()

    @property
    def contributors(self):
        """Get unique users who have contributed to this document."""
        user_ids = {v.uploaded_by for v in self.versions}
        user_ids.add(self.created_by)
        return User.query.filter(User.id.in_(user_ids)).all()

    def __repr__(self):
        return f'<Document {self.title}>'


class DocumentVersion(db.Model):
    __tablename__ = 'document_versions'

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), unique=True, nullable=False, default=generate_uuid, index=True)
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id'), nullable=False)
    version_number = db.Column(db.Integer, nullable=False)
    file_path = db.Column(db.String(255), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    file_size = db.Column(db.Integer, nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    change_note = db.Column(db.Text, default='')
    uploaded_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    uploaded_at = db.Column(db.DateTime, default=utc_now)

    uploader = db.relationship('User', foreign_keys=[uploaded_by])

    @property
    def file_size_display(self):
        size = self.file_size
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size < 1024:
                return f'{size:.1f} {unit}'
            size /= 1024
        return f'{size:.1f} TB'

    def __repr__(self):
        return f'<DocumentVersion {self.document_id} v{self.version_number}>'


class AuditLog(db.Model):
    __tablename__ = 'audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    action = db.Column(db.String(50), nullable=False, index=True)
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id'), nullable=True)
    version_id = db.Column(db.Integer, db.ForeignKey('document_versions.id'), nullable=True)
    detail = db.Column(db.Text, default='')
    ip_address = db.Column(db.String(45), default='')
    created_at = db.Column(db.DateTime, default=utc_now, index=True)

    document = db.relationship('Document', foreign_keys=[document_id])
    version = db.relationship('DocumentVersion', foreign_keys=[version_id])

    @property
    def action_label(self):
        labels = {
            'login': 'Login',
            'logout': 'Logout',
            'upload': 'Upload Dokumen',
            'update': 'Update Versi',
            'download': 'Download',
            'delete': 'Hapus Dokumen',
            'rollback': 'Rollback Versi',
            'user_change': 'Perubahan Pengguna',
            'password_change': 'Ganti Password',
            'permission_change': 'Perubahan Hak Akses',
            'category_change': 'Perubahan Kategori',
        }
        return labels.get(self.action, self.action)

    def __repr__(self):
        return f'<AuditLog {self.action} by user {self.user_id}>'


class Permission(db.Model):
    __tablename__ = 'permissions'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(64), unique=True, nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, default='')
    category = db.Column(db.String(50), default='general')

    role_permissions = db.relationship('RolePermission', backref='permission', lazy='dynamic',
                                       cascade='all, delete-orphan')
    user_permissions = db.relationship('UserPermission', backref='permission', lazy='dynamic',
                                       cascade='all, delete-orphan')

    def __repr__(self):
        return f'<Permission {self.code}>'


class RolePermission(db.Model):
    __tablename__ = 'role_permissions'
    __table_args__ = (db.UniqueConstraint('role', 'permission_id', name='uq_role_permission'),)

    id = db.Column(db.Integer, primary_key=True)
    role = db.Column(db.String(20), nullable=False, index=True)
    permission_id = db.Column(db.Integer, db.ForeignKey('permissions.id'), nullable=False)

    def __repr__(self):
        return f'<RolePermission {self.role}:{self.permission_id}>'


class UserPermission(db.Model):
    __tablename__ = 'user_permissions'
    __table_args__ = (db.UniqueConstraint('user_id', 'permission_id', name='uq_user_permission'),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    permission_id = db.Column(db.Integer, db.ForeignKey('permissions.id'), nullable=False)
    override = db.Column(db.String(10), nullable=False)  # 'allow' or 'deny'

    def __repr__(self):
        return f'<UserPermission {self.user_id}:{self.permission_id}:{self.override}>'


class CategoryAccess(db.Model):
    __tablename__ = 'category_access'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    role = db.Column(db.String(20), nullable=True)
    category_id = db.Column(db.Integer, db.ForeignKey('categories.id'), nullable=False)

    def __repr__(self):
        return f'<CategoryAccess cat:{self.category_id} user:{self.user_id} role:{self.role}>'


class LoginAttempt(db.Model):
    __tablename__ = 'login_attempts'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), nullable=False, index=True)
    ip_address = db.Column(db.String(45), default='')
    success = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utc_now, index=True)

    def __repr__(self):
        return f'<LoginAttempt {self.username} success={self.success}>'


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))
