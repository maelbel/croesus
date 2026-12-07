"""link a liability to the account holding what it paid for

A loan can name the account of what it bought (the flat a mortgage paid for, the car…), so
Liabilities and Accounts can show the two together. Optional; existing loans have none.

Revision ID: c3e8b1f40a27
Revises: a7c41e2d9b10
Create Date: 2026-12-08 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c3e8b1f40a27'
down_revision: str | Sequence[str] | None = 'a7c41e2d9b10'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('liabilities') as batch_op:
        batch_op.add_column(sa.Column('linked_account_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_liabilities_linked_account_id'), ['linked_account_id'], unique=False)
        batch_op.create_foreign_key(
            'fk_liabilities_linked_account_id_accounts', 'accounts', ['linked_account_id'], ['id'], ondelete='SET NULL'
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('liabilities') as batch_op:
        batch_op.drop_constraint('fk_liabilities_linked_account_id_accounts', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_liabilities_linked_account_id'))
        batch_op.drop_column('linked_account_id')
