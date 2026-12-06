"""add kept separate payees

Payee pairs the user said aren't the same ("Keep separate" on a duplicate suggestion), so they're
never suggested again. The table starts empty; nothing else changes.

Revision ID: 6f3deaf18d25
Revises: 419bbfa747f5
Create Date: 2026-12-07 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '6f3deaf18d25'
down_revision: str | Sequence[str] | None = '419bbfa747f5'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'kept_separate_payees',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('payee_id', sa.Integer(), nullable=False),
        sa.Column('other_payee_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ['payee_id'], ['payees.id'], name='fk_kept_separate_payees_payee_id_payees', ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['other_payee_id'], ['payees.id'], name='fk_kept_separate_payees_other_payee_id_payees', ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_kept_separate_payees_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'payee_id', 'other_payee_id', name='uq_kept_separate_payees'),
    )
    op.create_index(op.f('ix_kept_separate_payees_payee_id'), 'kept_separate_payees', ['payee_id'], unique=False)
    op.create_index(op.f('ix_kept_separate_payees_other_payee_id'), 'kept_separate_payees', ['other_payee_id'], unique=False)
    op.create_index(op.f('ix_kept_separate_payees_user_id'), 'kept_separate_payees', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_kept_separate_payees_user_id'), table_name='kept_separate_payees')
    op.drop_index(op.f('ix_kept_separate_payees_other_payee_id'), table_name='kept_separate_payees')
    op.drop_index(op.f('ix_kept_separate_payees_payee_id'), table_name='kept_separate_payees')
    op.drop_table('kept_separate_payees')
