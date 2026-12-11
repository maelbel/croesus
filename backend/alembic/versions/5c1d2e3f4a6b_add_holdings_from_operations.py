"""add holdings from operations

Whether an investment account's holdings are computed from its operations ledger (#188, rule 4).
See app/modules/wealth/services/derived_holdings.py.

Revision ID: 5c1d2e3f4a6b
Revises: 27f12c82bc34
Create Date: 2026-12-11 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5c1d2e3f4a6b'
down_revision: Union[str, Sequence[str], None] = '27f12c82bc34'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('accounts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('holdings_from_operations', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('accounts', schema=None) as batch_op:
        batch_op.drop_column('holdings_from_operations')
