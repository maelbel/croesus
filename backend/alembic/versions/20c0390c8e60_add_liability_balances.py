"""add liability balance history and contribution/repayment rule actions

A loan's balance over time (liability_balances), like valuations are for accounts: entries typed
by hand plus entries derived from repayments. Each existing loan gets one manual entry for today
with its current remaining_amount, so nothing changes until repayments or new balances are added.
Rules can also mark matching debits as contributions to an investment account or repayments of a
loan.

Revision ID: 20c0390c8e60
Revises: 048da2d218d3
Create Date: 2026-12-06 10:00:00.000000

"""
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = '20c0390c8e60'
down_revision: str | Sequence[str] | None = '048da2d218d3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

liabilities = sa.table(
    'liabilities',
    sa.column('id', sa.Integer),
    sa.column('user_id', sa.Integer),
    sa.column('remaining_amount', sa.Numeric(14, 2)),
)
liability_balances = sa.table(
    'liability_balances',
    sa.column('user_id', sa.Integer),
    sa.column('liability_id', sa.Integer),
    sa.column('date', sa.Date),
    sa.column('amount', sa.Numeric(14, 2)),
    sa.column('note', sa.String),
    sa.column('created_at', sa.DateTime),
)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'liability_balances',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('liability_id', sa.Integer(), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('note', sa.String(length=200), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ['liability_id'], ['liabilities.id'], name='fk_liability_balances_liability_id_liabilities', ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_liability_balances_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_liability_balances_liability_id'), 'liability_balances', ['liability_id'], unique=False)
    op.create_index(op.f('ix_liability_balances_user_id'), 'liability_balances', ['user_id'], unique=False)

    with op.batch_alter_table('rules') as batch_op:
        batch_op.add_column(sa.Column('contribution_account_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('repayment_liability_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            'fk_rules_contribution_account_id_accounts', 'accounts', ['contribution_account_id'], ['id'], ondelete='CASCADE'
        )
        batch_op.create_foreign_key(
            'fk_rules_repayment_liability_id_liabilities', 'liabilities', ['repayment_liability_id'], ['id'],
            ondelete='CASCADE',
        )

    conn = op.get_bind()
    now = datetime.now(UTC).replace(tzinfo=None)
    for liability_id, user_id, remaining in conn.execute(
        sa.select(liabilities.c.id, liabilities.c.user_id, liabilities.c.remaining_amount)
    ):
        conn.execute(
            liability_balances.insert().values(
                user_id=user_id, liability_id=liability_id, date=now.date(), amount=remaining, note=None, created_at=now
            )
        )


def downgrade() -> None:
    """Downgrade schema. Loans keep their current remaining_amount; rules that only marked
    contributions or repayments, and those links, are removed."""
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM links WHERE kind IN ('contribution', 'repayment')"))
    conn.execute(
        sa.text(
            "DELETE FROM rules WHERE category_id IS NULL AND payee_id IS NULL "
            "AND (contribution_account_id IS NOT NULL OR repayment_liability_id IS NOT NULL)"
        )
    )
    with op.batch_alter_table('rules') as batch_op:
        batch_op.drop_constraint('fk_rules_repayment_liability_id_liabilities', type_='foreignkey')
        batch_op.drop_constraint('fk_rules_contribution_account_id_accounts', type_='foreignkey')
        batch_op.drop_column('repayment_liability_id')
        batch_op.drop_column('contribution_account_id')

    op.drop_index(op.f('ix_liability_balances_user_id'), table_name='liability_balances')
    op.drop_index(op.f('ix_liability_balances_liability_id'), table_name='liability_balances')
    op.drop_table('liability_balances')
