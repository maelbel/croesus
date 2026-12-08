"""add a savings kind to accounts

Which regulated savings account an account is (Livret A, LDDS, LEP, other), so Insights and Pulse
can compare its deposits with its legal ceiling. Optional; existing accounts have none.

Revision ID: b5d2e7a91c40
Revises: c3e8b1f40a27
Create Date: 2026-12-08 15:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b5d2e7a91c40'
down_revision: str | Sequence[str] | None = 'c3e8b1f40a27'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SAVINGS_KINDS = ('LIVRET_A', 'LDDS', 'LEP', 'OTHER')


def upgrade() -> None:
    """Upgrade schema."""
    savings_kind = sa.Enum(*SAVINGS_KINDS, name='savingskind')
    savings_kind.create(op.get_bind(), checkfirst=True)
    with op.batch_alter_table('accounts') as batch_op:
        batch_op.add_column(sa.Column('savings_kind', savings_kind, nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('accounts') as batch_op:
        batch_op.drop_column('savings_kind')
    sa.Enum(name='savingskind').drop(op.get_bind(), checkfirst=True)
