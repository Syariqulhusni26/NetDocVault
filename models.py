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
    clearance_level = db.Column(db.Integer, nullable=False, default=1, server_default='1')  # 0=publik..3=rahasia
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
            'bypass_category_restrictions': ['bypass_category_restrictions'],
            'ai.gunakan': ['ai.gunakan'],
            'ai.lihat_riwayat_sendiri': ['ai.lihat_riwayat_sendiri'],
            'ai.kelola': ['ai.kelola'],
            'ai.lihat_semua_riwayat': ['ai.lihat_semua_riwayat'],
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
    classification = db.Column(db.String(20), nullable=False, default='internal', server_default='internal', index=True)
    ai_indexable = db.Column(db.Boolean, nullable=False, default=True, server_default=db.text('1'))

    versions = db.relationship('DocumentVersion', backref='document', lazy='dynamic',
                                foreign_keys='DocumentVersion.document_id',
                                order_by='DocumentVersion.version_number.desc()')
    current_version = db.relationship('DocumentVersion',
                                      foreign_keys=[current_version_id],
                                      post_update=True)
    chunks = db.relationship('DocChunk', backref='document', lazy='dynamic',
                             cascade='all, delete-orphan')
    ingestion_jobs = db.relationship('IngestionJob', backref='document', lazy='dynamic',
                                     cascade='all, delete-orphan')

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
    render_pdf_path = db.Column(db.String(255), nullable=True)
    page_count = db.Column(db.Integer, nullable=True)
    extract_status = db.Column(db.String(30), nullable=True)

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
            'ai.query': 'Pertanyaan Asisten AI',
            'ai.refused': 'Penolakan Asisten AI',
            'ai.error': 'Error Asisten AI',
            'ai.feedback': 'Umpan Balik AI',
            'ai.reindex': 'Reindex Dokumen AI',
            'ai.settings_changed': 'Perubahan Pengaturan AI',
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


# ==============================================================================
# AI Document Assistant (RAG) Models
# ==============================================================================

class DocChunk(db.Model):
    __tablename__ = 'doc_chunks'
    __table_args__ = (
        db.Index('ix_doc_chunks_doc_ver_active', 'document_id', 'version_id', 'is_active'),
    )

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), unique=True, nullable=False, default=generate_uuid, index=True)
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id', ondelete='CASCADE'), nullable=False)
    version_id = db.Column(db.Integer, db.ForeignKey('document_versions.id', ondelete='CASCADE'), nullable=False)
    chunk_index = db.Column(db.Integer, nullable=False, default=0)
    text = db.Column(db.Text, nullable=False)
    text_hash = db.Column(db.String(64), nullable=False, index=True)
    location_type = db.Column(db.String(20), nullable=False, default='page')  # page / line_range / sheet / visio_page
    page_start = db.Column(db.Integer, nullable=True)
    page_end = db.Column(db.Integer, nullable=True)
    line_start = db.Column(db.Integer, nullable=True)
    line_end = db.Column(db.Integer, nullable=True)
    sheet_name = db.Column(db.String(120), nullable=True)
    section_path = db.Column(db.String(512), nullable=False, default='')
    heading = db.Column(db.String(255), nullable=False, default='')
    is_ocr = db.Column(db.Boolean, nullable=False, default=False)
    token_count = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=False, index=True)
    embedding_model = db.Column(db.String(100), nullable=False, default='')
    pipeline_version = db.Column(db.String(32), nullable=False, default='v1')
    created_at = db.Column(db.DateTime, default=utc_now)

    version = db.relationship('DocumentVersion', foreign_keys=[version_id])

    def __repr__(self):
        return f'<DocChunk doc={self.document_id} ver={self.version_id} idx={self.chunk_index}>'


db.event.listen(
    DocChunk.__table__,
    'after_create',
    db.DDL(
        "CREATE VIRTUAL TABLE IF NOT EXISTS doc_chunks_fts USING fts5("
        "text, heading, section_path, content='doc_chunks', content_rowid='id', "
        "tokenize='unicode61 tokenchars ''._-:/'''"
        ")"
    ).execute_if(dialect='sqlite'),
)


class IngestionJob(db.Model):
    __tablename__ = 'ingestion_jobs'
    __table_args__ = (
        db.UniqueConstraint('version_id', 'pipeline_version', name='uq_ingestion_version_pipeline'),
    )

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id', ondelete='CASCADE'), nullable=False, index=True)
    version_id = db.Column(db.Integer, db.ForeignKey('document_versions.id', ondelete='CASCADE'), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='queued', index=True)  # queued/processing/indexed/failed/skipped/no_text
    attempts = db.Column(db.Integer, nullable=False, default=0)
    error_code = db.Column(db.String(64), nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    pipeline_version = db.Column(db.String(32), nullable=False, default='v1')
    locked_by = db.Column(db.String(120), nullable=True)
    locked_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now, index=True)
    started_at = db.Column(db.DateTime, nullable=True)
    finished_at = db.Column(db.DateTime, nullable=True)

    version = db.relationship('DocumentVersion', foreign_keys=[version_id])

    def __repr__(self):
        return f'<IngestionJob {self.id} ver={self.version_id} status={self.status}>'


class AIConversation(db.Model):
    __tablename__ = 'ai_conversations'

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), unique=True, nullable=False, default=generate_uuid, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    title = db.Column(db.String(255), nullable=False, default='Percakapan Baru')
    created_at = db.Column(db.DateTime, default=utc_now)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, index=True)

    user = db.relationship('User', backref=db.backref('ai_conversations', lazy='dynamic', cascade='all, delete-orphan'))
    messages = db.relationship('AIMessage', backref='conversation', lazy='dynamic',
                               order_by='AIMessage.created_at.asc()', cascade='all, delete-orphan')

    def __repr__(self):
        return f'<AIConversation {self.public_id} user={self.user_id}>'


class AIMessage(db.Model):
    __tablename__ = 'ai_messages'

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), unique=True, nullable=False, default=generate_uuid, index=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('ai_conversations.id', ondelete='CASCADE'), nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False)  # 'user' or 'assistant'
    content = db.Column(db.Text, nullable=False, default='')
    status = db.Column(db.String(20), nullable=False, default='answered', index=True)  # answered/refused/error
    language = db.Column(db.String(10), nullable=False, default='id')
    model = db.Column(db.String(100), nullable=True)
    latency_ms = db.Column(db.Integer, nullable=True)
    request_id = db.Column(db.String(64), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utc_now, index=True)

    citations = db.relationship('AIMessageCitation', backref='message', lazy='dynamic',
                                order_by='AIMessageCitation.rank.asc()', cascade='all, delete-orphan')
    feedbacks = db.relationship('AIFeedback', backref='message', lazy='dynamic',
                                cascade='all, delete-orphan')

    def __repr__(self):
        return f'<AIMessage {self.id} role={self.role} status={self.status}>'


class AIMessageCitation(db.Model):
    __tablename__ = 'ai_message_citations'

    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey('ai_messages.id', ondelete='CASCADE'), nullable=False, index=True)
    chunk_id = db.Column(db.Integer, db.ForeignKey('doc_chunks.id', ondelete='SET NULL'), nullable=True)
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id', ondelete='SET NULL'), nullable=True)
    version_id = db.Column(db.Integer, db.ForeignKey('document_versions.id', ondelete='SET NULL'), nullable=True)
    doc_title_snapshot = db.Column(db.String(255), nullable=False)
    version_number_snapshot = db.Column(db.Integer, nullable=False)
    location_label_snapshot = db.Column(db.String(120), nullable=False, default='')
    section_path_snapshot = db.Column(db.String(512), nullable=False, default='')
    rank = db.Column(db.Integer, nullable=False, default=1)
    score = db.Column(db.Float, nullable=False, default=0.0)

    chunk = db.relationship('DocChunk', foreign_keys=[chunk_id])
    document = db.relationship('Document', foreign_keys=[document_id])
    version = db.relationship('DocumentVersion', foreign_keys=[version_id])

    def __repr__(self):
        return f'<AIMessageCitation msg={self.message_id} rank={self.rank}>'


class AIFeedback(db.Model):
    __tablename__ = 'ai_feedback'

    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey('ai_messages.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    rating = db.Column(db.String(10), nullable=False)  # 'up' or 'down'
    reason = db.Column(db.String(64), nullable=True)
    comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now)

    user = db.relationship('User', foreign_keys=[user_id])

    def __repr__(self):
        return f'<AIFeedback msg={self.message_id} rating={self.rating}>'


class AISetting(db.Model):
    __tablename__ = 'ai_settings'

    key = db.Column(db.String(100), primary_key=True)
    value = db.Column(db.Text, nullable=True)
    updated_by = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)

    updater = db.relationship('User', foreign_keys=[updated_by])

    def __repr__(self):
        return f'<AISetting {self.key}>'


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))
