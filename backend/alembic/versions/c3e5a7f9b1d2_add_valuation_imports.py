"""add valuation imports

Valuation history imported from a spreadsheet (#174): each import's counts, the accounts it wrote
to and what undo needs to put things back; and the layout each user last read a spreadsheet with.
See app/modules/wealth/models/valuation_import.py.

Revision ID: c3e5a7f9b1d2
Revises: b8d4f0e2a305
Create Date: 2026-12-13 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'c3e5a7f9b1d2'
down_revision: str | Sequence[str] | None = 'b8d4f0e2a305'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('valuation_imports',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('format', sa.String(length=10), nullable=False),
    sa.Column('account_ids', sa.JSON(), nullable=False),
    sa.Column('added_count', sa.Integer(), nullable=False),
    sa.Column('changed_count', sa.Integer(), nullable=False),
    sa.Column('unchanged_count', sa.Integer(), nullable=False),
    sa.Column('skipped_count', sa.Integer(), nullable=False),
    sa.Column('rejected_count', sa.Integer(), nullable=False),
    sa.Column('before', sa.JSON(), nullable=False),
    sa.Column('imported_at', sa.DateTime(), nullable=False),
    sa.Column('undone_at', sa.DateTime(), nullable=True),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_valuation_imports_user_id_users'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_valuation_imports_user_id'), 'valuation_imports', ['user_id'], unique=False)
    op.create_table('valuation_sheet_layouts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('settings', sa.JSON(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_valuation_sheet_layouts_user_id_users'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', name='uq_valuation_sheet_layouts_user_id')
    )
    op.create_index(op.f('ix_valuation_sheet_layouts_user_id'), 'valuation_sheet_layouts', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_valuation_sheet_layouts_user_id'), table_name='valuation_sheet_layouts')
    op.drop_table('valuation_sheet_layouts')
    op.drop_index(op.f('ix_valuation_imports_user_id'), table_name='valuation_imports')
    op.drop_table('valuation_imports')
