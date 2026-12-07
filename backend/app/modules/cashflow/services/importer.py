"""Turning a bank file into ledger rows: preview, then confirm.

Both steps run the same plan_import() on the uploaded bytes, so the preview shows exactly what
confirming will save, and the file never has to be kept between the two requests. The review can
also rehearse the save itself (rehearse_import): commit_import runs for real, its outcome is read,
and the session is rolled back, so the categories it shows are the ones Save will set.
"""

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.cashflow.models import CategorySource, CsvLayout, Import, Transaction
from app.modules.cashflow.schemas.csv import CsvLayout as CsvLayoutSettings
from app.modules.cashflow.services.allocations import resync_all_liabilities
from app.modules.cashflow.services.csv_import import read_csv
from app.modules.cashflow.services.errors import ImportFileError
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
    ParsedTransaction,
    Statement,
    looks_like_ofx,
    parse_ofx,
)
from app.modules.cashflow.services.payees import assign_payees
from app.modules.cashflow.services.recurring import detect_recurring, match_payments
from app.modules.cashflow.services.rules import apply_rules
from app.modules.cashflow.services.splits import delete_parts_where
from app.modules.cashflow.services.transfers import annotate, pair_transfers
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
    # For a duplicate: the category of the transaction already in the ledger.
    existing_category_id: int | None = None


@dataclass(frozen=True)
class RowOutcome:
    """What saving does to one new row, as commit_import leaves it."""

    category_id: int | None
    category_by_rule: bool
    transfer_account_id: int | None  # the other account of a transfer between your own accounts
    contribution_account_id: int | None
    repayment_liability_id: int | None
    recurring: bool  # matched a recurring payment

    @property
    def left_to_categorize(self) -> bool:
        """Still needs a category: moving money to your own accounts doesn't."""
        return self.category_id is None and self.transfer_account_id is None and self.contribution_account_id is None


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


def _existing_keys(db: Session, account_id: int, keys: list[str]) -> dict[str, int | None]:
    """The keys already in the account's ledger, each with its transaction's category."""
    found: dict[str, int | None] = {}
    for start in range(0, len(keys), _KEY_LOOKUP_CHUNK):
        chunk = keys[start : start + _KEY_LOOKUP_CHUNK]
        found.update(
            db.query(Transaction.dedup_key, Transaction.category_id).filter(
                Transaction.account_id == account_id, Transaction.dedup_key.in_(chunk)
            )
        )
    return found


OFX_EXTENSIONS = (".ofx", ".qfx")


def is_ofx_file(data: bytes, file_name: str) -> bool:
    """OFX/QFX by content, or by an .ofx/.qfx name (so such a file that isn't really OFX is
    refused as OFX rather than misread as CSV). Everything else is treated as CSV."""
    return looks_like_ofx(data) or file_name.lower().endswith(OFX_EXTENSIONS)


def parse_statement(data: bytes, file_name: str, csv_layout: CsvLayoutSettings | None) -> Statement:
    if is_ofx_file(data, file_name):
        return parse_ofx(data)
    if csv_layout is None:
        raise ImportFileError("This is a CSV file: choose how to read its columns first.")
    return read_csv(data, csv_layout)


def plan_import(
    db: Session, account: Account, data: bytes, file_name: str = "", csv_layout: CsvLayoutSettings | None = None
) -> ImportPlan:
    """Parse the file and classify every row; writes nothing. Raises ImportFileError for a file
    that can't be imported at all."""
    statement = parse_statement(data, file_name, csv_layout)
    if statement.currency and statement.currency.upper() != account.currency.value:
        raise ImportFileError(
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
            PlannedRow(
                status="duplicate" if duplicate else "new",
                date=txn.date,
                amount=txn.amount,
                label=txn.label,
                existing_category_id=already_imported.get(key),
            )
        )
        if duplicate:
            plan.duplicate_count += 1
        else:
            plan.new.append((txn, key))
    row_word = "Line" if statement.format == "csv" else "Row"
    plan.rows += [
        PlannedRow(status="rejected", date=None, amount=None, label=None, reason=f"{row_word} {row.index}: {row.reason}")
        for row in statement.rejected
    ]

    movements = Movements(ledger_movements(db, account.id) + [(txn.date, txn.amount) for txn, _ in plan.new])
    plan.reconciliation = reconcile(
        statement.balance, statement.balance_date, manual_anchors(db, account.id), movements
    )
    return plan


def save_csv_layout(db: Session, account: Account, layout: CsvLayoutSettings) -> CsvLayout:
    """Remember the layout for the account's next CSV file."""
    saved = db.query(CsvLayout).filter(CsvLayout.account_id == account.id).one_or_none()
    if saved is None:
        saved = CsvLayout(user_id=account.user_id, account_id=account.id, settings=layout.model_dump())
        db.add(saved)
    else:
        saved.settings = layout.model_dump()
    db.flush()
    return saved


def saved_csv_layout(db: Session, account: Account) -> CsvLayoutSettings | None:
    saved = db.query(CsvLayout).filter(CsvLayout.account_id == account.id).one_or_none()
    if saved is None:
        return None
    try:
        return CsvLayoutSettings.model_validate(saved.settings)
    except ValueError:
        return None  # saved by an older version with different rules: start over


def saved_csv_layouts(db: Session, user_id: int) -> list[tuple[CsvLayout, CsvLayoutSettings]]:
    """Every account's saved layout, oldest account first; one saved by an older version with
    different rules is left out, as saved_csv_layout leaves it out."""
    rows = db.query(CsvLayout).filter(CsvLayout.user_id == user_id).order_by(CsvLayout.account_id)
    layouts = []
    for row in rows:
        try:
            layouts.append((row, CsvLayoutSettings.model_validate(row.settings)))
        except ValueError:
            continue
    return layouts


def commit_import(
    db: Session, account: Account, plan: ImportPlan, file_name: str, csv_layout: CsvLayoutSettings | None = None
) -> Import:
    if plan.statement.format == "csv" and csv_layout is not None:
        save_csv_layout(db, account, csv_layout)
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
        check_status=plan.reconciliation.status if plan.reconciliation else None,
        check_difference=plan.reconciliation.difference if plan.reconciliation else None,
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
    new_ids = [t.id for t in transactions]
    assign_payees(db, account.user_id, new_ids)
    apply_rules(db, account.user_id, new_ids)  # after payees: a rule's payee wins over the guessed one
    pair_transfers(db, account.user_id, new_ids)
    # Known recurring payments first, so they aren't suggested a second time.
    match_payments(db, account.user_id, new_ids)
    detect_recurring(db, account.user_id)
    sync_ledger_valuations(db, account.id)
    publish(
        db,
        TRANSACTIONS_IMPORTED,
        user_id=account.user_id,
        account_id=account.id,
        transaction_ids=[t.id for t in transactions],
    )
    return bank_import


def rehearse_import(db: Session, account: Account, plan: ImportPlan, file_name: str) -> list[RowOutcome]:
    """What saving the plan would do to each of its new rows, in plan.new's order: runs
    commit_import for real (payees, rules, transfers, repayments, recurring payments), reads the
    result, then rolls the session back. The caller must have nothing pending it wants to keep."""
    try:
        bank_import = commit_import(db, account, plan, file_name)
        saved = (
            db.query(Transaction).filter(Transaction.import_id == bank_import.id).order_by(Transaction.id).all()
        )
        annotate(db, account.user_id, saved)
        counterparts = dict(
            db.query(Transaction.id, Transaction.account_id).filter(
                Transaction.id.in_([t.transfer_with for t in saved if t.transfer_with is not None] or [0])
            )
        )
        return [
            RowOutcome(
                category_id=t.category_id,
                category_by_rule=t.category_source == CategorySource.RULE,
                transfer_account_id=counterparts.get(t.transfer_with) if t.transfer_with is not None else None,
                contribution_account_id=t.contribution_to,
                repayment_liability_id=t.repayment_of,
                recurring=t.recurring_of is not None,
            )
            for t in saved
        ]
    finally:
        db.rollback()


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def can_undo(bank_import: Import, now: datetime | None = None) -> bool:
    return bank_import.undone_at is None and (now or _now()) - bank_import.imported_at <= UNDO_WINDOW


def undo_import(db: Session, bank_import: Import) -> None:
    """Remove everything the import added: its transactions (edited or not) and their links. The
    import itself stays in the history, marked undone with how many transactions went."""
    ids = [row_id for (row_id,) in db.query(Transaction.id).filter(Transaction.import_id == bank_import.id)]
    remove_links_of_many(db, bank_import.user_id, "transaction", ids)
    delete_parts_where(db, bank_import.user_id, Transaction.import_id == bank_import.id)
    db.query(Transaction).filter(Transaction.import_id == bank_import.id).delete(synchronize_session=False)
    account_id = bank_import.account_id
    bank_import.undone_at = _now()
    bank_import.removed_count = len(ids)
    db.flush()
    sync_ledger_valuations(db, account_id)
    resync_all_liabilities(db, bank_import.user_id)  # some of them may have been repayments
