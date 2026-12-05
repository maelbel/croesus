"""add payees and pair existing transfers

Payees built from cleaned bank labels (with aliases left by merges), a payee on each transaction,
and rules that can set a payee instead of (or as well as) a category; see app/modules/cashflow.

Existing data is backfilled so the new behaviour applies to it too:
- every transaction gets the payee its label names (a frozen copy of
  services/payee_names.py, so this migration's result never changes);
- existing transfers between a user's own accounts are paired (links of kind "transfer"), with
  the same rules as services/transfers.py: same amount, opposite signs, two accounts, at most 3
  days apart, closest date wins, ties left alone.

Revision ID: 048da2d218d3
Revises: 5e59ce437993
Create Date: 2026-12-05 21:00:00.000000

"""
import re
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = '048da2d218d3'
down_revision: str | Sequence[str] | None = '5e59ce437993'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# --- Frozen copy of services/payee_names.py at the time of this migration ----------------------
_PREFIXES = [
    "PAIEMENT PAR CARTE", "PAIEMENT CB", "ACHAT CB", "CARTE BANCAIRE", "PRLV SEPA", "PRELEVEMENT SEPA",
    "PRÉLÈVEMENT SEPA", "PRELEVEMENT", "PRÉLÈVEMENT", "VIR SEPA INST", "VIR SEPA", "VIREMENT SEPA", "VIR INST",
    "VIREMENT", "RETRAIT DAB", "RETRAIT", "ECHEANCE PRET", "ÉCHÉANCE PRÊT", "AVOIR CB", "CARTE", "PRLV", "VIR", "CB",
]
_PREFIX = re.compile(r"^(?:" + "|".join(re.escape(p) for p in _PREFIXES) + r")\b[\s:.-]*", re.IGNORECASE)
_NOISE = [
    re.compile(r"\b(?:FACTURE|FACT)\s+CARTE\s+DU\s+\S+", re.IGNORECASE),
    re.compile(r"\bCARTE\s+[X\d*]{4,}\S*", re.IGNORECASE),
    re.compile(r"\b[X*]{2,}\d{2,}\b", re.IGNORECASE),
    re.compile(r"\b\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?\b"),
    re.compile(r"\b(?:[ÉE]CH[ÉE]ANCE\s+)?N\s*[°º]\s*\d+", re.IGNORECASE),
    re.compile(
        r"\b(?:JANVIER|F[ÉE]VRIER|MARS|AVRIL|MAI|JUIN|JUILLET|AO[ÛU]T|SEPTEMBRE|OCTOBRE|NOVEMBRE|D[ÉE]CEMBRE"
        r"|JANUARY|FEBRUARY|MARCH|APRIL|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b\d{4,}\b"),
    re.compile(r"\b(?:DU|LE)\s*$", re.IGNORECASE),
]
_SPACES = re.compile(r"\s+")
_EDGES = re.compile(r"^[\s\-_.,:;/*]+|[\s\-_.,:;/*]+$")


def _payee_name(label: str) -> str | None:
    text = _SPACES.sub(" ", label).strip()
    for _ in range(2):
        text = _PREFIX.sub("", text)
    for pattern in _NOISE:
        text = pattern.sub(" ", text)
    text = _EDGES.sub("", _SPACES.sub(" ", text))
    if len(text) < 2 or not re.search(r"[A-Za-zÀ-ÿ]", text):
        return None
    return text[:200]


def _payee_key(name: str) -> str:
    return _SPACES.sub(" ", name).strip().casefold()[:200]


# -----------------------------------------------------------------------------------------------

transactions = sa.table(
    'transactions',
    sa.column('id', sa.Integer),
    sa.column('user_id', sa.Integer),
    sa.column('account_id', sa.Integer),
    sa.column('date', sa.Date),
    sa.column('amount', sa.Numeric(14, 2)),
    sa.column('label_clean', sa.String),
    sa.column('payee_id', sa.Integer),
)
payees = sa.table(
    'payees',
    sa.column('id', sa.Integer),
    sa.column('user_id', sa.Integer),
    sa.column('name', sa.String),
    sa.column('key', sa.String),
    sa.column('created_at', sa.DateTime),
)
links = sa.table(
    'links',
    sa.column('id', sa.Integer),
    sa.column('user_id', sa.Integer),
    sa.column('source_type', sa.String),
    sa.column('source_id', sa.Integer),
    sa.column('target_type', sa.String),
    sa.column('target_id', sa.Integer),
    sa.column('kind', sa.String),
    # The real column type: PostgreSQL won't take plain text into its linkorigin enum.
    sa.column('origin', sa.Enum('RULE', 'AUTO', 'USER', name='linkorigin')),
    sa.column('created_at', sa.DateTime),
)


def _backfill_payees(conn) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    known: dict[tuple[int, str], int] = {}
    rows = conn.execute(sa.select(transactions.c.id, transactions.c.user_id, transactions.c.label_clean)).all()
    for transaction_id, user_id, label in rows:
        name = _payee_name(label or "")
        if name is None:
            continue
        key = (user_id, _payee_key(name))
        if key not in known:
            conn.execute(payees.insert().values(user_id=user_id, name=name, key=key[1], created_at=now))
            known[key] = conn.execute(
                sa.select(payees.c.id).where(payees.c.user_id == user_id, payees.c.key == key[1])
            ).scalar_one()
        conn.execute(transactions.update().where(transactions.c.id == transaction_id).values(payee_id=known[key]))


def _backfill_transfers(conn) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    rows = conn.execute(
        sa.select(
            transactions.c.id, transactions.c.user_id, transactions.c.account_id, transactions.c.date, transactions.c.amount
        ).order_by(transactions.c.date, transactions.c.id)
    ).all()
    paired: set[int] = set()
    for row in rows:
        if row.id in paired or row.amount == 0:
            continue
        candidates = sorted(
            (abs((other.date - row.date).days), other.id, other)
            for other in rows
            if other.user_id == row.user_id
            and other.account_id != row.account_id
            and other.amount == -row.amount
            and abs((other.date - row.date).days) <= 3
            and other.id not in paired
        )
        if not candidates or (len(candidates) > 1 and candidates[0][0] == candidates[1][0]):
            continue
        other = candidates[0][2]
        debit, credit = (row, other) if row.amount < 0 else (other, row)
        conn.execute(
            links.insert().values(
                user_id=row.user_id,
                source_type='transaction',
                source_id=debit.id,
                target_type='transaction',
                target_id=credit.id,
                kind='transfer',
                origin='AUTO',
                created_at=now,
            )
        )
        paired.update((row.id, other.id))


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'payees',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('key', sa.String(length=200), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_payees_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'key', name='uq_payees_user_key'),
    )
    op.create_index(op.f('ix_payees_user_id'), 'payees', ['user_id'], unique=False)
    op.create_table(
        'payee_aliases',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('key', sa.String(length=200), nullable=False),
        sa.Column('payee_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['payee_id'], ['payees.id'], name='fk_payee_aliases_payee_id_payees', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_payee_aliases_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'key', name='uq_payee_aliases_user_key'),
    )
    op.create_index(op.f('ix_payee_aliases_payee_id'), 'payee_aliases', ['payee_id'], unique=False)
    op.create_index(op.f('ix_payee_aliases_user_id'), 'payee_aliases', ['user_id'], unique=False)

    with op.batch_alter_table('rules') as batch_op:
        batch_op.add_column(sa.Column('payee_id', sa.Integer(), nullable=True))
        batch_op.alter_column('category_id', existing_type=sa.Integer(), nullable=True)
        batch_op.create_foreign_key('fk_rules_payee_id_payees', 'payees', ['payee_id'], ['id'], ondelete='CASCADE')

    with op.batch_alter_table('transactions') as batch_op:
        batch_op.add_column(sa.Column('payee_id', sa.Integer(), nullable=True))
        batch_op.create_index(op.f('ix_transactions_payee_id'), ['payee_id'], unique=False)
        batch_op.create_foreign_key(
            'fk_transactions_payee_id_payees', 'payees', ['payee_id'], ['id'], ondelete='SET NULL'
        )

    conn = op.get_bind()
    _backfill_payees(conn)
    _backfill_transfers(conn)


def downgrade() -> None:
    """Downgrade schema. Payees, payee-only rules and transfer pairs are removed."""
    conn = op.get_bind()
    conn.execute(links.delete().where(links.c.kind == 'transfer'))
    conn.execute(sa.text("DELETE FROM rules WHERE category_id IS NULL"))

    with op.batch_alter_table('transactions') as batch_op:
        batch_op.drop_constraint('fk_transactions_payee_id_payees', type_='foreignkey')
        batch_op.drop_index(op.f('ix_transactions_payee_id'))
        batch_op.drop_column('payee_id')

    with op.batch_alter_table('rules') as batch_op:
        batch_op.drop_constraint('fk_rules_payee_id_payees', type_='foreignkey')
        batch_op.alter_column('category_id', existing_type=sa.Integer(), nullable=False)
        batch_op.drop_column('payee_id')

    op.drop_index(op.f('ix_payee_aliases_user_id'), table_name='payee_aliases')
    op.drop_index(op.f('ix_payee_aliases_payee_id'), table_name='payee_aliases')
    op.drop_table('payee_aliases')
    op.drop_index(op.f('ix_payees_user_id'), table_name='payees')
    op.drop_table('payees')
