"""add the net worth projection's choices to Insights settings

A target amount, and the user's own monthly saving and yearly return for the projection (none:
the Cash flow average and 3%).

Revision ID: a4c6e8f0b2d5
Revises: f3b5d7a9c1e4
Create Date: 2026-12-09 14:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a4c6e8f0b2d5'
down_revision: str | Sequence[str] | None = 'f3b5d7a9c1e4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('insights_settings') as batch_op:
        batch_op.add_column(sa.Column('projection_target', sa.Numeric(precision=14, scale=2), nullable=True))
        batch_op.add_column(sa.Column('projection_saving', sa.Numeric(precision=14, scale=2), nullable=True))
        batch_op.add_column(sa.Column('projection_return', sa.Numeric(precision=6, scale=4), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('insights_settings') as batch_op:
        batch_op.drop_column('projection_return')
        batch_op.drop_column('projection_saving')
        batch_op.drop_column('projection_target')
