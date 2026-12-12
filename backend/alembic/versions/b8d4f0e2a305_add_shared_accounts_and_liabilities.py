"""add shared accounts and liabilities

Whether an account or a loan is visible, read-only, to the other members of its owner's household
(#205). Everything existing stays private.

Revision ID: b8d4f0e2a305
Revises: a7c3e9d1f204
Create Date: 2026-12-12 16:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'b8d4f0e2a305'
down_revision: str | Sequence[str] | None = 'a7c3e9d1f204'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    for table in ('accounts', 'liabilities'):
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(sa.Column('shared', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    """Downgrade schema."""
    for table in ('liabilities', 'accounts'):
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_column('shared')
