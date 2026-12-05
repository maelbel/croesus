"""add categories and rules

Two-level transaction categories, the rules that set them, and each transaction's category and
who set it (a rule or the user); see app/modules/cashflow. Envelopes link to categories through
the existing links table, so no table is needed for that.

Revision ID: 5e59ce437993
Revises: f710ad2bbeba
Create Date: 2026-12-05 18:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '5e59ce437993'
down_revision: str | Sequence[str] | None = 'f710ad2bbeba'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

category_source = sa.Enum('MANUAL', 'RULE', name='categorysource')


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'categories',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('parent_id', sa.Integer(), nullable=True),
        sa.Column('key', sa.String(length=64), nullable=True),
        sa.Column('name', sa.String(length=100), nullable=True),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['parent_id'], ['categories.id'], name='fk_categories_parent_id_categories', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_categories_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'key', name='uq_categories_user_key'),
    )
    op.create_index(op.f('ix_categories_parent_id'), 'categories', ['parent_id'], unique=False)
    op.create_index(op.f('ix_categories_user_id'), 'categories', ['user_id'], unique=False)

    op.create_table(
        'rules',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('label_operator', sa.Enum('CONTAINS', 'STARTS_WITH', 'REGEX', name='labeloperator'), nullable=False),
        sa.Column('label_value', sa.String(length=200), nullable=False),
        sa.Column('amount_min', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('amount_max', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('account_id', sa.Integer(), nullable=True),
        sa.Column('category_id', sa.Integer(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], name='fk_rules_account_id_accounts', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['category_id'], ['categories.id'], name='fk_rules_category_id_categories', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_rules_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_rules_user_id'), 'rules', ['user_id'], unique=False)

    # An existing table: the enum type and the foreign key need explicit handling (PostgreSQL
    # doesn't create the type for an added column; SQLite needs batch mode for the key).
    category_source.create(op.get_bind(), checkfirst=True)
    with op.batch_alter_table('transactions') as batch_op:
        batch_op.add_column(sa.Column('category_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('category_source', category_source, nullable=True))
        batch_op.create_index(op.f('ix_transactions_category_id'), ['category_id'], unique=False)
        batch_op.create_foreign_key(
            'fk_transactions_category_id_categories', 'categories', ['category_id'], ['id'], ondelete='SET NULL'
        )


def downgrade() -> None:
    """Downgrade schema. Transactions lose their categories."""
    with op.batch_alter_table('transactions') as batch_op:
        batch_op.drop_constraint('fk_transactions_category_id_categories', type_='foreignkey')
        batch_op.drop_index(op.f('ix_transactions_category_id'))
        batch_op.drop_column('category_source')
        batch_op.drop_column('category_id')
    category_source.drop(op.get_bind(), checkfirst=True)

    op.drop_index(op.f('ix_rules_user_id'), table_name='rules')
    op.drop_table('rules')
    sa.Enum(name='labeloperator').drop(op.get_bind(), checkfirst=True)
    op.drop_index(op.f('ix_categories_user_id'), table_name='categories')
    op.drop_index(op.f('ix_categories_parent_id'), table_name='categories')
    op.drop_table('categories')
