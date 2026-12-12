"""A history file against the account's operations ledger: preview, then confirm, then undo.

Both preview and confirm run plan_operations() on the uploaded bytes, so the review shows exactly
what confirming saves, and the file never has to be kept between the two requests. Each row is
new, a duplicate (its dedup key is already in the account's ledger, or earlier in the same file)
or rejected with its reason. Operations are matched to the account's holdings (ISIN, then symbol,
then exact name) for `asset_id`; one on a security the account doesn't hold is kept unmatched.

In this first step (#188 PR a) operations are stored and listed only: no figure reads them yet.
"""

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.modules.wealth.models import (
    Account,
    Asset,
    InvestmentOperation,
    OperationCsvLayout,
    OperationImport,
    OperationType,
)
from app.modules.wealth.schemas.operation_import import (
    OperationCsvLayout as OperationCsvLayoutSettings,
)
from app.modules.wealth.services.holding_matcher import HoldingMatcher
from app.modules.wealth.services.operation_import.csv import (
    read_operations_csv,
    type_for,
)
from app.modules.wealth.services.operation_import.ofx import parse_operations_ofx
from app.modules.wealth.services.operation_import.statement import (
    OperationStatement,
    ParsedOperation,
)
from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.layouts import valid_layouts
from app.platform.file_import.ofx import is_ofx_file

UNDO_WINDOW = timedelta(days=30)
_KEY_LOOKUP_CHUNK = 500


@dataclass(frozen=True)
class PlannedOperation:
    status: str  # "new" | "duplicate" | "rejected"
    operation: ParsedOperation | None
    asset_id: int | None = None
    reason: str | None = None


@dataclass
class OperationPlan:
    statement: OperationStatement
    rows: list[PlannedOperation] = field(default_factory=list)
    new: list[tuple[ParsedOperation, str, int | None]] = field(default_factory=list)  # (operation, key, asset_id)
    duplicate_count: int = 0

    @property
    def rejected_count(self) -> int:
        return len(self.statement.rejected)


def parse_operation_file(data: bytes, file_name: str, layout: OperationCsvLayoutSettings | None) -> OperationStatement:
    if is_ofx_file(data, file_name):
        return parse_operations_ofx(data)
    if layout is None:
        raise ImportFileError("This is a CSV file: choose how to read its columns first.")
    return read_operations_csv(data, layout)


def dedup_keys(account_id: int, operations: list[ParsedOperation]) -> list[str]:
    """The broker's FITID when it gives one. Otherwise a hash of the operation plus its occurrence
    index, so two identical operations the same day stay two rows while re-importing the same
    file matches them again."""
    seen: Counter[tuple] = Counter()
    keys = []
    for operation in operations:
        if operation.fitid:
            keys.append(f"fitid:{operation.fitid}"[:128])
            continue
        identity = (
            operation.date.isoformat(), operation.type.value, operation.isin or operation.symbol or operation.name or "",
            str(operation.quantity or ""), str(operation.amount),
        )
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
            key for (key,) in db.query(InvestmentOperation.dedup_key).filter(
                InvestmentOperation.account_id == account_id, InvestmentOperation.dedup_key.in_(chunk)
            )
        )
    return found


def plan_operations(
    db: Session, account: Account, data: bytes, file_name: str = "", layout: OperationCsvLayoutSettings | None = None
) -> OperationPlan:
    """Read the file and classify every row; writes nothing. Raises ImportFileError for a file
    that can't be imported at all."""
    statement = parse_operation_file(data, file_name, layout)
    if statement.currency and statement.currency.upper() != account.currency.value:
        raise ImportFileError(
            f"The file is in {statement.currency.upper()} but the account is in {account.currency.value}."
        )
    holdings = HoldingMatcher(db.query(Asset).filter(Asset.account_id == account.id).order_by(Asset.id).all(), once=False)
    keys = dedup_keys(account.id, statement.operations)
    already = _existing_keys(db, account.id, keys)
    plan = OperationPlan(statement=statement)
    in_this_file: set[str] = set()
    for operation, key in zip(statement.operations, keys, strict=True):
        asset, _ = holdings.match(operation.isin, operation.symbol, operation.name)
        asset_id = asset.id if asset is not None else None
        duplicate = key in already or key in in_this_file
        in_this_file.add(key)
        plan.rows.append(PlannedOperation(status="duplicate" if duplicate else "new", operation=operation, asset_id=asset_id))
        if duplicate:
            plan.duplicate_count += 1
        else:
            plan.new.append((operation, key, asset_id))
    row_word = "Line" if statement.format == "csv" else "Operation"
    plan.rows += [
        PlannedOperation(status="rejected", operation=None, reason=f"{row_word} {row.index}: {row.reason}")
        for row in statement.rejected
    ]
    return plan


def type_labels(plan: OperationPlan, layout: OperationCsvLayoutSettings | None) -> list[tuple[str, int, object, bool]]:
    """CSV only: each type label in the file, its row count, the type its rows get and whether
    that's a guess. Most frequent first."""
    mapping = layout.type_labels if layout else {}
    labels = sorted(plan.statement.label_counts.items(), key=lambda item: (-item[1], item[0]))
    return [(label, count, *type_for(label, mapping)) for label, count in labels]


def commit_operations(
    db: Session, account: Account, plan: OperationPlan, file_name: str, layout: OperationCsvLayoutSettings | None = None
) -> OperationImport:
    if plan.statement.format == "csv" and layout is not None:
        save_operation_layout(db, account, layout)
    record = OperationImport(
        user_id=account.user_id,
        account_id=account.id,
        file_name=file_name,
        format=plan.statement.format,
        new_count=len(plan.new),
        duplicate_count=plan.duplicate_count,
        rejected_count=plan.rejected_count,
    )
    db.add(record)
    db.flush()
    db.add_all(
        InvestmentOperation(
            user_id=account.user_id,
            account_id=account.id,
            import_id=record.id,
            date=operation.date,
            type=operation.type,
            asset_id=asset_id,
            isin=operation.isin,
            symbol=operation.symbol,
            name=operation.name,
            quantity=operation.quantity,
            price=operation.price,
            fees=operation.fees,
            amount=operation.amount,
            split_ratio=operation.split_ratio,
            label=operation.label,
            dedup_key=key,
        )
        for operation, key, asset_id in plan.new
    )
    db.flush()
    return record


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def can_undo(record: OperationImport, now: datetime | None = None) -> bool:
    return record.undone_at is None and (now or _now()) - record.imported_at <= UNDO_WINDOW


def undo_operations(db: Session, record: OperationImport) -> None:
    """Remove every operation the import added. The import stays in the history, marked undone
    with how many operations went."""
    removed = (
        db.query(InvestmentOperation)
        .filter(InvestmentOperation.import_id == record.id)
        .delete(synchronize_session=False)
    )
    record.undone_at = _now()
    record.removed_count = removed
    db.flush()


def forget_asset(db: Session, asset_id: int) -> None:
    """A holding was removed: its operations stay, no longer matched to it."""
    db.query(InvestmentOperation).filter(InvestmentOperation.asset_id == asset_id).update(
        {InvestmentOperation.asset_id: None}, synchronize_session=False
    )


# --- The ledger --------------------------------------------------------------------------------


def list_operations(
    db: Session, account_id: int, types: list[OperationType] | None, limit: int, offset: int
) -> tuple[list[InvestmentOperation], int]:
    """The account's operations, newest first, and how many match in all."""
    query = db.query(InvestmentOperation).filter(InvestmentOperation.account_id == account_id)
    if types:
        query = query.filter(InvestmentOperation.type.in_(types))
    total = query.with_entities(func.count(InvestmentOperation.id)).scalar() or 0
    items = query.order_by(InvestmentOperation.date.desc(), InvestmentOperation.id.desc()).limit(limit).offset(offset).all()
    return items, total


def date_range(plan: OperationPlan) -> tuple[date | None, date | None]:
    days = [row.operation.date for row in plan.rows if row.operation is not None]
    return min(days, default=None), max(days, default=None)


# --- Remembered CSV layouts --------------------------------------------------------------------


def save_operation_layout(db: Session, account: Account, layout: OperationCsvLayoutSettings) -> OperationCsvLayout:
    saved = db.query(OperationCsvLayout).filter(OperationCsvLayout.account_id == account.id).one_or_none()
    if saved is None:
        saved = OperationCsvLayout(user_id=account.user_id, account_id=account.id, settings=layout.model_dump(mode="json"))
        db.add(saved)
    else:
        saved.settings = layout.model_dump(mode="json")
    db.flush()
    return saved


def saved_operation_layout(db: Session, account: Account) -> OperationCsvLayoutSettings | None:
    saved = db.query(OperationCsvLayout).filter(OperationCsvLayout.account_id == account.id).one_or_none()
    if saved is None:
        return None
    try:
        return OperationCsvLayoutSettings.model_validate(saved.settings)
    except ValueError:
        return None  # saved by an older version with different rules: start over


def saved_operation_layouts(db: Session, user_id: int) -> list[tuple[OperationCsvLayout, OperationCsvLayoutSettings]]:
    """Every account's saved layout, oldest account first; one saved by an older version with
    different rules is left out, as saved_operation_layout leaves it out."""
    rows = db.query(OperationCsvLayout).filter(OperationCsvLayout.user_id == user_id).order_by(OperationCsvLayout.account_id)
    return valid_layouts(rows, OperationCsvLayoutSettings)
