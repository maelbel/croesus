"""add recurring payments and budget settings

Recurring payments (bills, subscriptions, income) found in the ledger and confirmed by the user;
their payments are links of kind "recurring". Budget settings hold the "everything else" monthly
budget used by "left to spend". Both tables start empty: detection fills the first one on the
next import or when asked.

Revision ID: d6abc3b65028
Revises: 20c0390c8e60
Create Date: 2026-12-05 23:23:19.122000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd6abc3b65028'
down_revision: str | Sequence[str] | None = '20c0390c8e60'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENUMS = ('recurringkind', 'recurringstatus', 'recurringinterval')


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'budget_settings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('everything_else_monthly', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_budget_settings_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', name='uq_budget_settings_user'),
    )
    op.create_index(op.f('ix_budget_settings_user_id'), 'budget_settings', ['user_id'], unique=False)

    op.create_table(
        'recurring',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('payee_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.Enum('INCOME', 'EXPENSE', name='recurringkind'), nullable=False),
        sa.Column('status', sa.Enum('SUGGESTED', 'CONFIRMED', 'DISMISSED', name='recurringstatus'), nullable=False),
        sa.Column('interval', sa.Enum('WEEKLY', 'MONTHLY', 'YEARLY', name='recurringinterval'), nullable=False),
        sa.Column('anchor_day', sa.Integer(), nullable=False),
        sa.Column('anchor_month', sa.Integer(), nullable=True),
        sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ['account_id'], ['accounts.id'], name='fk_recurring_account_id_accounts', ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(['payee_id'], ['payees.id'], name='fk_recurring_payee_id_payees', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_recurring_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_recurring_account_id'), 'recurring', ['account_id'], unique=False)
    op.create_index(op.f('ix_recurring_payee_id'), 'recurring', ['payee_id'], unique=False)
    op.create_index(op.f('ix_recurring_user_id'), 'recurring', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema. Recurring payments, their payment links and the budget settings are
    removed; transactions are untouched."""
    op.get_bind().execute(sa.text("DELETE FROM links WHERE kind = 'recurring'"))
    op.drop_index(op.f('ix_recurring_user_id'), table_name='recurring')
    op.drop_index(op.f('ix_recurring_payee_id'), table_name='recurring')
    op.drop_index(op.f('ix_recurring_account_id'), table_name='recurring')
    op.drop_table('recurring')
    for name in ENUMS:
        sa.Enum(name=name).drop(op.get_bind(), checkfirst=True)
    op.drop_index(op.f('ix_budget_settings_user_id'), table_name='budget_settings')
    op.drop_table('budget_settings')
