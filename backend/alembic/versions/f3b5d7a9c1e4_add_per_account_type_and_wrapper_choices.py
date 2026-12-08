"""add the PER account type, and wrapper choices to Insights settings

A PER (plan d'épargne retraite) can now be recorded as its own account type, so Insights knows
whether you have one. Insights settings gain whether you're eligible for a LEP (income-tested:
the app doesn't know your income) and the wrappers you marked "Not for me".

Revision ID: f3b5d7a9c1e4
Revises: e2a4c6f8b913
Create Date: 2026-12-09 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'f3b5d7a9c1e4'
down_revision: str | Sequence[str] | None = 'e2a4c6f8b913'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = ('CHECKING', 'REGULATED_SAVINGS', 'PEA', 'LIFE_INSURANCE', 'BROKERAGE', 'CRYPTO', 'REAL_ESTATE', 'SCPI', 'OTHER')
AFTER = ('CHECKING', 'REGULATED_SAVINGS', 'PEA', 'LIFE_INSURANCE', 'PER', 'BROKERAGE', 'CRYPTO', 'REAL_ESTATE', 'SCPI', 'OTHER')


def upgrade() -> None:
    """Upgrade schema."""
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("ALTER TYPE accounttype ADD VALUE IF NOT EXISTS 'PER'")
    else:
        with op.batch_alter_table('accounts') as batch_op:
            batch_op.alter_column(
                'type', existing_type=sa.Enum(*BEFORE, name='accounttype'), type_=sa.Enum(*AFTER, name='accounttype'),
                existing_nullable=False,
            )
    with op.batch_alter_table('insights_settings') as batch_op:
        batch_op.add_column(sa.Column('lep_eligible', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('hidden_wrappers', sa.JSON(), nullable=False, server_default='[]'))
    with op.batch_alter_table('insights_settings') as batch_op:
        batch_op.alter_column('lep_eligible', server_default=None)
        batch_op.alter_column('hidden_wrappers', server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('insights_settings') as batch_op:
        batch_op.drop_column('hidden_wrappers')
        batch_op.drop_column('lep_eligible')
    # A PER becomes "other": the type it would have been recorded as before.
    op.execute("UPDATE accounts SET type = 'OTHER' WHERE type = 'PER'")
    if op.get_bind().dialect.name != 'postgresql':  # PostgreSQL can't drop an enum value; it stays unused.
        with op.batch_alter_table('accounts') as batch_op:
            batch_op.alter_column(
                'type', existing_type=sa.Enum(*AFTER, name='accounttype'), type_=sa.Enum(*BEFORE, name='accounttype'),
                existing_nullable=False,
            )
