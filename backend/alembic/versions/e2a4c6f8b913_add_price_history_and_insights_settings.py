"""add price history and Insights settings

Daily closes of market symbols (indexes, funds, exchange rates), kept so Insights can compare
investments with an index without asking Yahoo again for days already stored; and what each user
compares them with.

Revision ID: e2a4c6f8b913
Revises: b5d2e7a91c40
Create Date: 2026-12-08 21:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'e2a4c6f8b913'
down_revision: str | Sequence[str] | None = 'b5d2e7a91c40'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'price_series',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('symbol', sa.String(length=30), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('first_date', sa.Date(), nullable=False),
        sa.Column('fetched_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('symbol'),
    )
    op.create_table(
        'price_history',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('symbol', sa.String(length=30), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('close', sa.Numeric(precision=20, scale=8), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('symbol', 'date', name='uq_price_history_symbol_date'),
    )
    op.create_index(op.f('ix_price_history_symbol'), 'price_history', ['symbol'], unique=False)
    op.create_table(
        'insights_settings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('benchmark_kind', sa.Enum('INDEX', 'SYMBOL', 'RATE', name='benchmarkkind'), nullable=False),
        sa.Column('benchmark_symbol', sa.String(length=30), nullable=True),
        sa.Column('benchmark_rate', sa.Numeric(precision=6, scale=4), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', name='uq_insights_settings_user'),
    )
    op.create_index(op.f('ix_insights_settings_user_id'), 'insights_settings', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_insights_settings_user_id'), table_name='insights_settings')
    op.drop_table('insights_settings')
    sa.Enum(name='benchmarkkind').drop(op.get_bind(), checkfirst=True)
    op.drop_index(op.f('ix_price_history_symbol'), table_name='price_history')
    op.drop_table('price_history')
    op.drop_table('price_series')
