"""add budget month plans

What each envelope (and "everything else") is planned to get, month by month (#189). The current
month starts with today's figures: each envelope's target and the "everything else" amount. The
old columns stay, kept equal to the current month's plan.

Revision ID: 8e2f4a6c1b3d
Revises: 5c1d2e3f4a6b
Create Date: 2026-12-11 18:00:00.000000

"""
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision: str = '8e2f4a6c1b3d'
down_revision: str | Sequence[str] | None = '5c1d2e3f4a6b'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'budget_month_plans',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('envelope_id', sa.Integer(), nullable=True),
        sa.Column('month', sa.Date(), nullable=False),
        sa.Column('planned', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ['envelope_id'], ['envelopes.id'], name='fk_budget_month_plans_envelope_id_envelopes', ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_budget_month_plans_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'envelope_id', 'month', name='uq_budget_month_plans'),
    )
    op.create_index(op.f('ix_budget_month_plans_envelope_id'), 'budget_month_plans', ['envelope_id'], unique=False)
    op.create_index(op.f('ix_budget_month_plans_user_id'), 'budget_month_plans', ['user_id'], unique=False)

    month = sa.bindparam('month', datetime.now(UTC).date().replace(day=1), type_=sa.Date())
    op.execute(
        sa.text(
            'INSERT INTO budget_month_plans (user_id, envelope_id, month, planned) '
            'SELECT user_id, id, :month, target_amount FROM envelopes WHERE target_amount IS NOT NULL'
        ).bindparams(month)
    )
    op.execute(
        sa.text(
            'INSERT INTO budget_month_plans (user_id, envelope_id, month, planned) '
            'SELECT user_id, NULL, :month, everything_else_monthly FROM budget_settings '
            'WHERE everything_else_monthly IS NOT NULL'
        ).bindparams(month)
    )


def downgrade() -> None:
    """Downgrade schema. The old columns already hold the current month's figures."""
    op.drop_index(op.f('ix_budget_month_plans_user_id'), table_name='budget_month_plans')
    op.drop_index(op.f('ix_budget_month_plans_envelope_id'), table_name='budget_month_plans')
    op.drop_table('budget_month_plans')
