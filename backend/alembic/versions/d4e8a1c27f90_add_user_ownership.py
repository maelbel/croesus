"""add per-user ownership (user_id) to every user-data table

Existing rows go to the oldest user — the seeded admin or the OIDC user on an install that has
one — or to a new implicit `local` user when there is none (desktop app, or auth disabled).
If that isn't the user the current auth configuration resolves to, startup moves the data over
(see app.core.ownership.adopt_single_owner_data).

Revision ID: d4e8a1c27f90
Revises: b5650195af0e
Create Date: 2026-12-05 12:00:00.000000

"""
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = 'd4e8a1c27f90'
down_revision: str | Sequence[str] | None = 'b5650195af0e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OWNED_TABLES = ['accounts', 'valuations', 'assets', 'liabilities', 'envelopes', 'dashboard_layouts']
LOCAL_USERNAME = 'local'

users = sa.table(
    'users',
    sa.column('id', sa.Integer),
    sa.column('username', sa.String),
    sa.column('password_hash', sa.String),
    sa.column('created_at', sa.DateTime),
)


def _has_rows(conn, table_name: str) -> bool:
    table = sa.table(table_name)
    return conn.execute(sa.select(sa.literal(1)).select_from(table).limit(1)).first() is not None


def _existing_owner_id(conn) -> int | None:
    """The oldest user, or a new `local` user if there's data but no user at all."""
    owner_id = conn.execute(sa.select(users.c.id).order_by(users.c.created_at, users.c.id).limit(1)).scalar()
    if owner_id is not None or not any(_has_rows(conn, t) for t in OWNED_TABLES):
        return owner_id
    conn.execute(
        users.insert().values(
            username=LOCAL_USERNAME,
            password_hash=None,
            created_at=datetime.now(UTC).replace(tzinfo=None),
        )
    )
    return conn.execute(sa.select(users.c.id).where(users.c.username == LOCAL_USERNAME)).scalar_one()


def upgrade() -> None:
    """Upgrade schema."""
    conn = op.get_bind()
    owner_id = _existing_owner_id(conn)

    for table_name in OWNED_TABLES:
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.add_column(sa.Column('user_id', sa.Integer(), nullable=True))

        if owner_id is not None:
            table = sa.table(table_name, sa.column('user_id', sa.Integer))
            conn.execute(table.update().values(user_id=owner_id))

        with op.batch_alter_table(table_name) as batch_op:
            batch_op.alter_column('user_id', existing_type=sa.Integer(), nullable=False)
            batch_op.create_index(f'ix_{table_name}_user_id', ['user_id'], unique=False)
            batch_op.create_foreign_key(f'fk_{table_name}_user_id_users', 'users', ['user_id'], ['id'])

    with op.batch_alter_table('dashboard_layouts') as batch_op:
        batch_op.create_unique_constraint('uq_dashboard_layouts_user_id', ['user_id'])


def downgrade() -> None:
    """Downgrade schema. Merges every owner's data back into one shared set."""
    with op.batch_alter_table('dashboard_layouts') as batch_op:
        batch_op.drop_constraint('uq_dashboard_layouts_user_id', type_='unique')

    for table_name in reversed(OWNED_TABLES):
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.drop_constraint(f'fk_{table_name}_user_id_users', type_='foreignkey')
            batch_op.drop_index(f'ix_{table_name}_user_id')
            batch_op.drop_column('user_id')
