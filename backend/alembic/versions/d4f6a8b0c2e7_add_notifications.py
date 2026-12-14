"""add notifications

Notifications (#178): each user's choices (every one off by default) and what was sent on which
channel, so nothing is sent twice. See app/platform/notifications.py.

Revision ID: d4f6a8b0c2e7
Revises: c3e5a7f9b1d2
Create Date: 2026-12-14 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'd4f6a8b0c2e7'
down_revision: str | Sequence[str] | None = 'c3e5a7f9b1d2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('notification_settings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('weekly_summary_enabled', sa.Boolean(), nullable=False),
    sa.Column('weekly_summary_day', sa.Integer(), nullable=False),
    sa.Column('weekly_summary_hour', sa.Integer(), nullable=False),
    sa.Column('weekly_summary_scope', sa.String(length=10), nullable=False),
    sa.Column('envelope_overspent_enabled', sa.Boolean(), nullable=False),
    sa.Column('stale_valuation_enabled', sa.Boolean(), nullable=False),
    sa.Column('stale_valuation_days', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_notification_settings_user_id_users'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', name='uq_notification_settings_user_id')
    )
    op.create_index(op.f('ix_notification_settings_user_id'), 'notification_settings', ['user_id'], unique=False)
    op.create_table('notification_log',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('key', sa.String(length=100), nullable=False),
    sa.Column('channel', sa.String(length=20), nullable=False),
    sa.Column('sent_at', sa.DateTime(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_notification_log_user_id_users'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'key', 'channel', name='uq_notification_log_user_key_channel')
    )
    op.create_index(op.f('ix_notification_log_user_id'), 'notification_log', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_notification_log_user_id'), table_name='notification_log')
    op.drop_table('notification_log')
    op.drop_index(op.f('ix_notification_settings_user_id'), table_name='notification_settings')
    op.drop_table('notification_settings')
