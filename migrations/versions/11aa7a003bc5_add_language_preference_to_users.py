"""add_language_preference_to_users

Revision ID: 11aa7a003bc5
Revises: d06b59d71d7d
Create Date: 2026-11-20 12:08:38.770008

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '11aa7a003bc5'
down_revision = 'd06b59d71d7d'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('language', sa.String(length=10), server_default='id', nullable=False))


def downgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('language')
