"""keep each import's balance check and undone imports

The balance check made when an import is confirmed (check_status, check_difference) is kept, so
the Imports history can show it later. Undoing an import now keeps its row, stamped with
undone_at and how many transactions it removed, instead of deleting it. Existing imports keep
null in all four columns: their check wasn't recorded, and none of them is undone.

Revision ID: a7c41e2d9b10
Revises: 6f3deaf18d25
Create Date: 2026-12-07 20:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a7c41e2d9b10'
down_revision: str | Sequence[str] | None = '6f3deaf18d25'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('imports') as batch_op:
        batch_op.add_column(sa.Column('check_status', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('check_difference', sa.Numeric(14, 2), nullable=True))
        batch_op.add_column(sa.Column('undone_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('removed_count', sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema. Undone imports go, as they did before this revision."""
    op.execute(sa.text('DELETE FROM imports WHERE undone_at IS NOT NULL'))
    with op.batch_alter_table('imports') as batch_op:
        batch_op.drop_column('removed_count')
        batch_op.drop_column('undone_at')
        batch_op.drop_column('check_difference')
        batch_op.drop_column('check_status')
