"""Turning a bank file into ledger rows: preview, then confirm.

Both steps run the same plan_import() on the uploaded bytes, so the preview shows exactly what
confirming will save, and the file never has to be kept between the two requests.
"""

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.cashflow.models import Import, Transaction
from app.modules.cashflow.services.labels import normalize_label
from app.modules.cashflow.services.ledger import (
    Movements,
    Reconciliation,
    ledger_movements,
    manual_anchors,
    reconcile,
    sync_ledger_valuations,
)
from app.modules.cashflow.services.ofx import (
    OfxError,
    ParsedTransaction,
    Statement,
    parse_ofx,
)
from app.modules.wealth.models import Account
from app.platform.events import TRANSACTIONS_IMPORTED, publish
from app.platform.links import remove_links_of_many

UNDO_WINDOW = timedelta(days=30)
_KEY_LOOKUP_CHUNK = 500


@dataclass(frozen=True)
class PlannedRow:
    status: str  # "new" | "duplicate" | "rejected"
    date: date | None
    amount: Decimal | None
    label: str | None
    reason: str | None = None


@dataclass
class ImportPlan:
    statement: Statement
    rows: list[PlannedRow] = field(default_factory=list)
    new: list[tuple[ParsedTransaction, str]] = field(default_factory=list)
    duplicate_count: int = 0
    reconciliation: Reconciliation | None = None

    @property
    def rejected_count(self) -> int:
        return len(self.statement.rejected)


def dedup_keys(account_id: int, transactions: list[ParsedTransaction]) -> list[str]:
    """The bank's FITID when it gives one. Otherwise a hash of the transaction plus its
    occurrence index that day, so two identical purchases on the same day stay two rows while
    re-importing the same day matches them again."""
    seen: Counter[tuple] = Counter()
    keys = []
    for txn in transactions:
        if txn.fitid:
            keys.append(f"fitid:{txn.fitid}"[:128])
            continue
        identity = (txn.date.isoformat(), str(txn.amount), normalize_label(txn.label))
        occurrence = seen[identity]
        seen[identity] += 1
        digest = hashlib.sha256("|".join((str(account_id), *identity, str(occurrence))).encode()).hexdigest()
        keys.append(f"hash:{digest}")
    return keys


def _existing_keys(db: Session, account_id: int, keys: list[str]) -> set[str]:
    found: set[str] = set()
    for start in range(0, len(keys), _KEY_LOOKUP_CHUNK):
        chunk = keys[start : start + _KEY_LOOKUP_CHUNK]
        found.update(
            key
            for (key,) in db.query(Transaction.dedup_key).filter(
                Transaction.account_id == account_id, Transaction.dedup_key.in_(chunk)
            )
        )
    return found


def plan_import(db: Session, account: Account, data: bytes) -> ImportPlan:
    """Parse the file and classify every row; writes nothing. Raises OfxError for a file that
    can't be imported at all."""
    statement = parse_ofx(data)
    if statement.currency and statement.currency.upper() != account.currency.value:
        raise OfxError(
            f"The file is in {statement.currency.upper()} but the account is in {account.currency.value}."
        )

    keys = dedup_keys(account.id, statement.transactions)
    already_imported = _existing_keys(db, account.id, keys)
    plan = ImportPlan(statement=statement)
    in_this_file: set[str] = set()
    for txn, key in zip(statement.transactions, keys, strict=True):
        duplicate = key in already_imported or key in in_this_file
        in_this_file.add(key)
        plan.rows.append(
            PlannedRow(status="duplicate" if duplicate else "new", date=txn.date, amount=txn.amount, label=txn.label)
        )
        if duplicate:
            plan.duplicate_count += 1
        else:
            plan.new.append((txn, key))
    plan.rows += [
        PlannedRow(status="rejected", date=None, amount=None, label=None, reason=f"Row {row.index}: {row.reason}")
        for row in statement.rejected
    ]

    movements = Movements(ledger_movements(db, account.id) + [(txn.date, txn.amount) for txn, _ in plan.new])
    plan.reconciliation = reconcile(
        statement.balance, statement.balance_date, manual_anchors(db, account.id), movements
    )
    return plan


def commit_import(db: Session, account: Account, plan: ImportPlan, file_name: str) -> Import:
    bank_import = Import(
        user_id=account.user_id,
        account_id=account.id,
        file_name=file_name,
        format=plan.statement.format,
        new_count=len(plan.new),
        duplicate_count=plan.duplicate_count,
        rejected_count=plan.rejected_count,
        balance=plan.statement.balance,
        balance_date=plan.statement.balance_date,
    )
    db.add(bank_import)
    db.flush()
    transactions = [
        Transaction(
            user_id=account.user_id,
            account_id=account.id,
            date=txn.date,
            amount=txn.amount,
            label=txn.label,
            import_id=bank_import.id,
            dedup_key=key,
        )
        for txn, key in plan.new
    ]
    db.add_all(transactions)
    db.flush()
    sync_ledger_valuations(db, account.id)
    publish(
        db,
        TRANSACTIONS_IMPORTED,
        user_id=account.user_id,
        account_id=account.id,
        transaction_ids=[t.id for t in transactions],
    )
    return bank_import


def can_undo(bank_import: Import, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC).replace(tzinfo=None)
    return now - bank_import.imported_at <= UNDO_WINDOW


def undo_import(db: Session, bank_import: Import) -> None:
    """Remove everything the import added: its transactions (edited or not) and their links."""
    ids = [row_id for (row_id,) in db.query(Transaction.id).filter(Transaction.import_id == bank_import.id)]
    remove_links_of_many(db, bank_import.user_id, "transaction", ids)
    db.query(Transaction).filter(Transaction.import_id == bank_import.id).delete(synchronize_session=False)
    account_id = bank_import.account_id
    db.delete(bank_import)
    db.flush()
    sync_ledger_valuations(db, account_id)
