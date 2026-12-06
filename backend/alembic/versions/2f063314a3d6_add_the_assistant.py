"""add the assistant

The Assistant app (off by default): its settings (provider, encrypted API key, permissions),
conversations and their messages, the activity log of requests sent to the provider, the
proposals the user confirmed, and monthly recaps. Every table starts empty; nothing else changes.

Revision ID: 2f063314a3d6
Revises: a93c1e5f7b20
Create Date: 2026-12-06 13:24:16.419909

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '2f063314a3d6'
down_revision: str | Sequence[str] | None = 'a93c1e5f7b20'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROVIDER_KINDS = ('OLLAMA', 'OPENAI_COMPATIBLE', 'ANTHROPIC')
ENUMS = ('providerkind', 'activitykind', 'messagerole', 'proposalkind')


def _provider_kind() -> sa.Enum:
    # Shared by two tables: created once below, so PostgreSQL doesn't try to create it twice.
    return postgresql.ENUM(*PROVIDER_KINDS, name='providerkind', create_type=False)


def _owner(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=f'fk_{table}_user_id_users')


def upgrade() -> None:
    """Upgrade schema."""
    sa.Enum(*PROVIDER_KINDS, name='providerkind').create(op.get_bind(), checkfirst=True)

    op.create_table(
        'assistant_settings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('provider', _provider_kind(), nullable=False),
        sa.Column('base_url', sa.String(length=500), nullable=True),
        sa.Column('model', sa.String(length=200), nullable=False),
        sa.Column('api_key_encrypted', sa.Text(), nullable=True),
        sa.Column('read_transactions', sa.Boolean(), nullable=False),
        sa.Column('read_accounts', sa.Boolean(), nullable=False),
        sa.Column('read_envelopes', sa.Boolean(), nullable=False),
        sa.Column('read_liabilities', sa.Boolean(), nullable=False),
        sa.Column('read_notes', sa.Boolean(), nullable=False),
        sa.Column('suggest_categories', sa.Boolean(), nullable=False),
        sa.Column('write_recap', sa.Boolean(), nullable=False),
        sa.Column('clean_payees', sa.Boolean(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        _owner('assistant_settings'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', name='uq_assistant_settings_user'),
    )
    op.create_index(op.f('ix_assistant_settings_user_id'), 'assistant_settings', ['user_id'], unique=False)

    op.create_table(
        'assistant_activity',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column(
            'kind',
            sa.Enum('TEST', 'CHAT', 'CATEGORY_SUGGESTIONS', 'PAYEE_SUGGESTIONS', 'MONTHLY_RECAP', name='activitykind'),
            nullable=False,
        ),
        sa.Column('provider', _provider_kind(), nullable=False),
        sa.Column('model', sa.String(length=200), nullable=False),
        sa.Column('tools', sa.JSON(), nullable=False),
        sa.Column('ok', sa.Boolean(), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        _owner('assistant_activity'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_assistant_activity_created_at'), 'assistant_activity', ['created_at'], unique=False)
    op.create_index(op.f('ix_assistant_activity_user_id'), 'assistant_activity', ['user_id'], unique=False)

    op.create_table(
        'assistant_conversations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        _owner('assistant_conversations'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_assistant_conversations_user_id'), 'assistant_conversations', ['user_id'], unique=False)

    op.create_table(
        'assistant_messages',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('conversation_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.Enum('USER', 'ASSISTANT', name='messagerole'), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('tools', sa.JSON(), nullable=False),
        sa.Column('proposals', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ['conversation_id'],
            ['assistant_conversations.id'],
            name='fk_assistant_messages_conversation_id_assistant_conversations',
            ondelete='CASCADE',
        ),
        _owner('assistant_messages'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_assistant_messages_conversation_id'), 'assistant_messages', ['conversation_id'], unique=False)
    op.create_index(op.f('ix_assistant_messages_user_id'), 'assistant_messages', ['user_id'], unique=False)

    op.create_table(
        'assistant_recaps',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('month', sa.Date(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('figures', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        _owner('assistant_recaps'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'month', name='uq_assistant_recaps_user_month'),
    )
    op.create_index(op.f('ix_assistant_recaps_user_id'), 'assistant_recaps', ['user_id'], unique=False)

    op.create_table(
        'assistant_confirmations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.Enum('CATEGORY', 'RULE', 'PAYEE_NAME', name='proposalkind'), nullable=False),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        _owner('assistant_confirmations'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_assistant_confirmations_created_at'), 'assistant_confirmations', ['created_at'], unique=False)
    op.create_index(op.f('ix_assistant_confirmations_user_id'), 'assistant_confirmations', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema. Everything the Assistant stored is removed; no other data is touched."""
    op.drop_index(op.f('ix_assistant_confirmations_user_id'), table_name='assistant_confirmations')
    op.drop_index(op.f('ix_assistant_confirmations_created_at'), table_name='assistant_confirmations')
    op.drop_table('assistant_confirmations')
    op.drop_index(op.f('ix_assistant_recaps_user_id'), table_name='assistant_recaps')
    op.drop_table('assistant_recaps')
    op.drop_index(op.f('ix_assistant_messages_user_id'), table_name='assistant_messages')
    op.drop_index(op.f('ix_assistant_messages_conversation_id'), table_name='assistant_messages')
    op.drop_table('assistant_messages')
    op.drop_index(op.f('ix_assistant_conversations_user_id'), table_name='assistant_conversations')
    op.drop_table('assistant_conversations')
    op.drop_index(op.f('ix_assistant_activity_user_id'), table_name='assistant_activity')
    op.drop_index(op.f('ix_assistant_activity_created_at'), table_name='assistant_activity')
    op.drop_table('assistant_activity')
    op.drop_index(op.f('ix_assistant_settings_user_id'), table_name='assistant_settings')
    op.drop_table('assistant_settings')
    for name in ENUMS:
        sa.Enum(name=name).drop(op.get_bind(), checkfirst=True)
