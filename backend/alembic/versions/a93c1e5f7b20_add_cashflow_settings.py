"""add cash flow settings

Holds the low-balance buffer Pulse compares projected balances with. The table starts empty: no
row means the default buffer (300.00).

Revision ID: a93c1e5f7b20
Revises: d6abc3b65028
Create Date: 2026-12-06 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a93c1e5f7b20'
down_revision: str | Sequence[str] | None = 'd6abc3b65028'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'cashflow_settings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('low_balance_buffer', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_cashflow_settings_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', name='uq_cashflow_settings_user'),
    )
    op.create_index(op.f('ix_cashflow_settings_user_id'), 'cashflow_settings', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_cashflow_settings_user_id'), table_name='cashflow_settings')
    op.drop_table('cashflow_settings')
