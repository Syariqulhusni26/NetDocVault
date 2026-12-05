"""add_ai_rag_foundation_tables_and_columns

Revision ID: 0e114f82ce61
Revises: 11aa7a003bc5
Create Date: 2026-12-04 16:26:27.059464

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0e114f82ce61'
down_revision = '11aa7a003bc5'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == 'sqlite'
    if is_sqlite:
        op.execute('PRAGMA foreign_keys=OFF')

    # 1. Extend existing tables (direct ADD COLUMN avoids SQLite table-rebuild FK issues)
    op.add_column('users', sa.Column('clearance_level', sa.Integer(), server_default='1', nullable=False))

    op.add_column('documents', sa.Column('classification', sa.String(length=20), server_default='internal', nullable=False))
    op.add_column('documents', sa.Column('ai_indexable', sa.Boolean(), server_default=sa.text('1'), nullable=False))
    op.create_index('ix_documents_classification', 'documents', ['classification'], unique=False)

    op.add_column('document_versions', sa.Column('render_pdf_path', sa.String(length=255), nullable=True))
    op.add_column('document_versions', sa.Column('page_count', sa.Integer(), nullable=True))
    op.add_column('document_versions', sa.Column('extract_status', sa.String(length=30), nullable=True))

    # Set existing admin users to highest clearance (3 = rahasia)
    op.execute("UPDATE users SET clearance_level = 3 WHERE role = 'admin'")

    # 2. Create doc_chunks table
    op.create_table(
        'doc_chunks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('public_id', sa.String(length=36), nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=False),
        sa.Column('version_id', sa.Integer(), nullable=False),
        sa.Column('chunk_index', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('text_hash', sa.String(length=64), nullable=False),
        sa.Column('location_type', sa.String(length=20), nullable=False, server_default='page'),
        sa.Column('page_start', sa.Integer(), nullable=True),
        sa.Column('page_end', sa.Integer(), nullable=True),
        sa.Column('line_start', sa.Integer(), nullable=True),
        sa.Column('line_end', sa.Integer(), nullable=True),
        sa.Column('sheet_name', sa.String(length=120), nullable=True),
        sa.Column('section_path', sa.String(length=512), nullable=False, server_default=''),
        sa.Column('heading', sa.String(length=255), nullable=False, server_default=''),
        sa.Column('is_ocr', sa.Boolean(), nullable=False, server_default=sa.text('0')),
        sa.Column('token_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('0')),
        sa.Column('embedding_model', sa.String(length=100), nullable=False, server_default=''),
        sa.Column('pipeline_version', sa.String(length=32), nullable=False, server_default='v1'),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['version_id'], ['document_versions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_doc_chunks_public_id', 'doc_chunks', ['public_id'], unique=True)
    op.create_index('ix_doc_chunks_text_hash', 'doc_chunks', ['text_hash'], unique=False)
    op.create_index('ix_doc_chunks_is_active', 'doc_chunks', ['is_active'], unique=False)
    op.create_index('ix_doc_chunks_doc_ver_active', 'doc_chunks', ['document_id', 'version_id', 'is_active'], unique=False)

    # Create FTS5 virtual table on SQLite
    bind = op.get_bind()
    if bind.dialect.name == 'sqlite':
        op.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS doc_chunks_fts USING fts5("
            "text, heading, section_path, content='doc_chunks', content_rowid='id', "
            "tokenize='unicode61 tokenchars ''._-:/'''"
            ")"
        )

    # 3. Create ingestion_jobs table
    op.create_table(
        'ingestion_jobs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=False),
        sa.Column('version_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='queued'),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('error_code', sa.String(length=64), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('pipeline_version', sa.String(length=32), nullable=False, server_default='v1'),
        sa.Column('locked_by', sa.String(length=120), nullable=True),
        sa.Column('locked_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['version_id'], ['document_versions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('version_id', 'pipeline_version', name='uq_ingestion_version_pipeline'),
    )
    op.create_index('ix_ingestion_jobs_document_id', 'ingestion_jobs', ['document_id'], unique=False)
    op.create_index('ix_ingestion_jobs_status', 'ingestion_jobs', ['status'], unique=False)
    op.create_index('ix_ingestion_jobs_created_at', 'ingestion_jobs', ['created_at'], unique=False)

    # 4. Create AI conversations, messages, citations, feedback, settings
    op.create_table(
        'ai_conversations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('public_id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=255), nullable=False, server_default='Percakapan Baru'),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ai_conversations_public_id', 'ai_conversations', ['public_id'], unique=True)
    op.create_index('ix_ai_conversations_user_id', 'ai_conversations', ['user_id'], unique=False)
    op.create_index('ix_ai_conversations_updated_at', 'ai_conversations', ['updated_at'], unique=False)

    op.create_table(
        'ai_messages',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('public_id', sa.String(length=36), nullable=False),
        sa.Column('conversation_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('content', sa.Text(), nullable=False, server_default=''),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='answered'),
        sa.Column('language', sa.String(length=10), nullable=False, server_default='id'),
        sa.Column('model', sa.String(length=100), nullable=True),
        sa.Column('latency_ms', sa.Integer(), nullable=True),
        sa.Column('request_id', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['conversation_id'], ['ai_conversations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ai_messages_public_id', 'ai_messages', ['public_id'], unique=True)
    op.create_index('ix_ai_messages_conversation_id', 'ai_messages', ['conversation_id'], unique=False)
    op.create_index('ix_ai_messages_status', 'ai_messages', ['status'], unique=False)
    op.create_index('ix_ai_messages_request_id', 'ai_messages', ['request_id'], unique=False)
    op.create_index('ix_ai_messages_created_at', 'ai_messages', ['created_at'], unique=False)

    op.create_table(
        'ai_message_citations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('message_id', sa.Integer(), nullable=False),
        sa.Column('chunk_id', sa.Integer(), nullable=True),
        sa.Column('document_id', sa.Integer(), nullable=True),
        sa.Column('version_id', sa.Integer(), nullable=True),
        sa.Column('doc_title_snapshot', sa.String(length=255), nullable=False),
        sa.Column('version_number_snapshot', sa.Integer(), nullable=False),
        sa.Column('location_label_snapshot', sa.String(length=120), nullable=False, server_default=''),
        sa.Column('section_path_snapshot', sa.String(length=512), nullable=False, server_default=''),
        sa.Column('rank', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('score', sa.Float(), nullable=False, server_default='0.0'),
        sa.ForeignKeyConstraint(['chunk_id'], ['doc_chunks.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['message_id'], ['ai_messages.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['version_id'], ['document_versions.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ai_message_citations_message_id', 'ai_message_citations', ['message_id'], unique=False)

    op.create_table(
        'ai_feedback',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('message_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('rating', sa.String(length=10), nullable=False),
        sa.Column('reason', sa.String(length=64), nullable=True),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['message_id'], ['ai_messages.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ai_feedback_message_id', 'ai_feedback', ['message_id'], unique=False)

    op.create_table(
        'ai_settings',
        sa.Column('key', sa.String(length=100), nullable=False),
        sa.Column('value', sa.Text(), nullable=True),
        sa.Column('updated_by', sa.Integer(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['updated_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('key'),
    )

    if is_sqlite:
        op.execute('PRAGMA foreign_keys=ON')


def downgrade():
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == 'sqlite'
    if is_sqlite:
        op.execute('PRAGMA foreign_keys=OFF')

    op.drop_table('ai_settings')
    op.drop_table('ai_feedback')
    op.drop_table('ai_message_citations')
    op.drop_table('ai_messages')
    op.drop_table('ai_conversations')
    op.drop_table('ingestion_jobs')

    bind = op.get_bind()
    if bind.dialect.name == 'sqlite':
        op.execute('DROP TABLE IF EXISTS doc_chunks_fts')

    op.drop_table('doc_chunks')

    with op.batch_alter_table('document_versions', schema=None) as batch_op:
        batch_op.drop_column('extract_status')
        batch_op.drop_column('page_count')
        batch_op.drop_column('render_pdf_path')

    with op.batch_alter_table('documents', schema=None) as batch_op:
        batch_op.drop_index('ix_documents_classification')
        batch_op.drop_column('ai_indexable')
        batch_op.drop_column('classification')

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('clearance_level')

    if is_sqlite:
        op.execute('PRAGMA foreign_keys=ON')
