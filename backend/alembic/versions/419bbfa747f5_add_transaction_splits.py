"""add transaction splits

One bank line split across categories: each part has its own category and amount, and the parts
add up to the transaction's amount. The table starts empty; nothing else changes.

Revision ID: 419bbfa747f5
Revises: 2f063314a3d6
Create Date: 2026-12-06 21:20:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '419bbfa747f5'
down_revision: str | Sequence[str] | None = '2f063314a3d6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'transaction_splits',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('transaction_id', sa.Integer(), nullable=False),
        sa.Column('category_id', sa.Integer(), nullable=True),
        sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ['transaction_id'], ['transactions.id'],
            name='fk_transaction_splits_transaction_id_transactions', ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['category_id'], ['categories.id'],
            name='fk_transaction_splits_category_id_categories', ondelete='SET NULL',
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_transaction_splits_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_transaction_splits_transaction_id'), 'transaction_splits', ['transaction_id'], unique=False)
    op.create_index(op.f('ix_transaction_splits_user_id'), 'transaction_splits', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_transaction_splits_user_id'), table_name='transaction_splits')
    op.drop_index(op.f('ix_transaction_splits_transaction_id'), table_name='transaction_splits')
    op.drop_table('transaction_splits')
