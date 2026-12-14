"""add notification e-mail

E-mail notifications (#178, design Decisions 8 to 13): each user's address, its confirmation (a
hashed 6-digit code, its expiry and the wrong attempts) and the e-mails' language.

Revision ID: f6b8d0e2a4c9
Revises: e5a7c9d1f3b8
Create Date: 2026-12-14 16:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'f6b8d0e2a4c9'
down_revision: str | Sequence[str] | None = 'e5a7c9d1f3b8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('notification_settings') as batch_op:
        batch_op.add_column(sa.Column('email', sa.String(length=254), nullable=True))
        batch_op.add_column(sa.Column('email_confirmed_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('email_language', sa.String(length=5), nullable=False, server_default='en'))
        batch_op.add_column(sa.Column('email_code_hash', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('email_code_expires_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('email_code_attempts', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('notification_settings') as batch_op:
        batch_op.drop_column('email_code_attempts')
        batch_op.drop_column('email_code_expires_at')
        batch_op.drop_column('email_code_hash')
        batch_op.drop_column('email_language')
        batch_op.drop_column('email_confirmed_at')
        batch_op.drop_column('email')
