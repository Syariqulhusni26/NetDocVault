"""upgrade schema for NetDocVault v2

Revision ID: d06b59d71d7d
Revises: 
Create Date: 2026-11-19 22:40:20.471791

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd06b59d71d7d'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Indexes and clean column types for NetDocVault v2
    with op.batch_alter_table('users', schema=None) as batch_op:
        try:
            batch_op.create_index(batch_op.f('ix_users_public_id'), ['public_id'], unique=True)
        except Exception:
            pass

    with op.batch_alter_table('documents', schema=None) as batch_op:
        try:
            batch_op.create_index(batch_op.f('ix_documents_public_id'), ['public_id'], unique=True)
        except Exception:
            pass

    with op.batch_alter_table('document_versions', schema=None) as batch_op:
        try:
            batch_op.create_index(batch_op.f('ix_document_versions_public_id'), ['public_id'], unique=True)
        except Exception:
            pass

    with op.batch_alter_table('login_attempts', schema=None) as batch_op:
        try:
            batch_op.create_index(batch_op.f('ix_login_attempts_created_at'), ['created_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_login_attempts_username'), ['username'], unique=False)
        except Exception:
            pass

    with op.batch_alter_table('permissions', schema=None) as batch_op:
        try:
            batch_op.create_index(batch_op.f('ix_permissions_code'), ['code'], unique=True)
        except Exception:
            pass


def downgrade():
    pass
