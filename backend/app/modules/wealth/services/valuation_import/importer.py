"""A valuations spreadsheet against the user's accounts: preview, then confirm, then undo (#174,
docs/design/spreadsheet-import.md).

Both preview and confirm run plan_valuations() on the uploaded bytes, so the review shows exactly
what confirming saves, and the file never has to be kept between the two requests.

Each value is compared with the account's own (manual) valuation of that day, the latest one when
the day has several: none, it's added; a different value, it's changed (or skipped when existing
values are kept); the same, nothing is written. A computed valuation (from holdings or from
transactions) is never edited: the import adds a manual one, which takes precedence over it, and
undo takes it away so the computed one comes back.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.ownership import scoped
from app.core.users import User
from app.modules.wealth.models import (
    Account,
    Valuation,
    ValuationImport,
    ValuationSheetLayout,
)
from app.modules.wealth.models.valuation import LEDGER_VALUATION_NOTE
from app.modules.wealth.schemas.valuation_import import ValuationLayout
from app.modules.wealth.services.holdings_valuation import (
    AUTO_VALUATION_NOTE,
    sync_account_valuation_from_holdings,
)
from app.modules.wealth.services.valuation_import.sheet import Sheet, read_sheet_file
from app.modules.wealth.services.valuation_import.values import (
    ReadValue,
    SheetValues,
    read_values,
)
from app.platform.events import VALUATION_RECORDED, publish
from app.platform.file_import.errors import ImportFileError

UNDO_WINDOW = timedelta(days=30)
IMPORTED_VALUATION_NOTE = "Imported from a spreadsheet"
COMPUTED_NOTES = frozenset({AUTO_VALUATION_NOTE, LEDGER_VALUATION_NOTE})


def own_accounts(db: Session, user: User) -> dict[int, Account]:
    """The accounts a spreadsheet can be imported into: the user's own, never another member's
    shared one (imports are owner-only since #205)."""
    return {account.id: account for account in scoped(db, Account, user).order_by(Account.name)}


@dataclass(frozen=True)
class PlannedValue:
    status: str  # "added" | "changed" | "unchanged" | "skipped"
    read: ReadValue
    existing: Valuation | None  # the day's manual valuation it changes
    computed: Valuation | None  # the day's computed valuation it takes precedence over

    @property
    def writes(self) -> bool:
        return self.status in ("added", "changed")


@dataclass
class ValuationPlan:
    sheet: Sheet
    read: SheetValues
    values: list[PlannedValue] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(value.status == status for value in self.values)

    @property
    def skipped_count(self) -> int:
        return self.read.skipped + self.count("skipped")

    @property
    def account_ids(self) -> list[int]:
        return sorted({value.read.account_id for value in self.values if value.writes})


# --- Planning ----------------------------------------------------------------------------------


def read_sheet_with(data: bytes, layout: ValuationLayout) -> Sheet:
    sheet = read_sheet_file(data, sheet=layout.sheet, delimiter=layout.delimiter)
    if sheet.format == "csv":
        if layout.delimiter is None:
            raise ImportFileError("This is a CSV file: choose its separator first.")
        if layout.date_format is None:
            raise ImportFileError("This is a CSV file: choose the format its dates are written in.")
    return sheet


def _existing(db: Session, values: Iterable[ReadValue]) -> dict[tuple[int, date], tuple[Valuation | None, Valuation | None]]:
    """For each (account, day) the file gives: the day's latest manual and latest computed
    valuation."""
    keys = {(value.account_id, value.date) for value in values}
    if not keys:
        return {}
    rows = (
        db.query(Valuation)
        .filter(
            Valuation.account_id.in_({account_id for account_id, _ in keys}),
            Valuation.date.in_({day for _, day in keys}),
        )
        .order_by(Valuation.id)
        .all()
    )
    found: dict[tuple[int, date], tuple[Valuation | None, Valuation | None]] = {}
    for row in rows:
        key = (row.account_id, row.date)
        if key not in keys:
            continue
        manual, computed = found.get(key, (None, None))
        if row.note in COMPUTED_NOTES:
            computed = row
        else:
            manual = row
        found[key] = (manual, computed)
    return found


def _plan_value(read: ReadValue, manual: Valuation | None, computed: Valuation | None, update_existing: bool) -> PlannedValue:
    if manual is None and computed is not None and computed.value == read.value:
        # Croesus already computed this figure (an export read back, #175): writing it as an entry
        # would only stop it from being recomputed.
        return PlannedValue(status="unchanged", read=read, existing=computed, computed=None)
    if manual is None:
        status = "added"
    elif manual.value == read.value:
        status = "unchanged"
    else:
        status = "changed" if update_existing else "skipped"
    return PlannedValue(status=status, read=read, existing=manual, computed=computed if manual is None else None)


def plan_valuations(
    db: Session, accounts: dict[int, Account], data: bytes, layout: ValuationLayout, update_existing: bool = True
) -> ValuationPlan:
    """Read the file and compare it with the accounts' valuations; writes nothing. `accounts` are
    the ones it may go into: the caller refuses a layout mapping any other. Raises
    ImportFileError for a file that can't be imported at all."""
    sheet = read_sheet_with(data, layout)
    currencies = {account_id: account.currency.value for account_id, account in accounts.items()}
    read = read_values(sheet, layout, currencies)
    existing = _existing(db, read.values)
    plan = ValuationPlan(sheet=sheet, read=read)
    plan.values = [
        _plan_value(value, *existing.get((value.account_id, value.date), (None, None)), update_existing)
        for value in read.values
    ]
    return plan


# --- Saving and undoing ------------------------------------------------------------------------


def _resync(db: Session, user_id: int, account_ids: Iterable[int]) -> None:
    """Computed valuations follow the manual ones: the ledger's (through the event) and the
    holdings' (today's)."""
    for account_id in account_ids:
        if db.get(Account, account_id) is None:
            continue
        sync_account_valuation_from_holdings(db, account_id)
        publish(db, VALUATION_RECORDED, user_id=user_id, account_id=account_id)


def commit_valuations(
    db: Session, user: User, plan: ValuationPlan, file_name: str, layout: ValuationLayout | None = None
) -> ValuationImport:
    """Apply the plan and keep what undo needs. Raises ImportFileError while an account the file
    names is neither mapped nor skipped. Saves `layout` for the user's next file when given."""
    if plan.read.unmapped:
        names = ", ".join(repr(label) for label in plan.read.unmapped)
        raise ImportFileError(f"Choose an account, or skip, for {names}.")

    added: list[Valuation] = []
    changed: list[dict] = []
    for planned in plan.values:
        read = planned.read
        if planned.status == "added":
            added.append(
                Valuation(
                    user_id=user.id,
                    account_id=read.account_id,
                    date=read.date,
                    value=read.value,
                    note=IMPORTED_VALUATION_NOTE,
                    fully_priced=True,
                )
            )
        elif planned.status == "changed" and planned.existing is not None:
            existing = planned.existing
            changed.append(
                {"id": existing.id, "value": str(existing.value), "note": existing.note, "fully_priced": existing.fully_priced}
            )
            existing.value = read.value
            existing.fully_priced = True
    db.add_all(added)
    db.flush()

    if layout is not None:
        save_layout(db, user, layout)
    record = ValuationImport(
        user_id=user.id,
        file_name=file_name,
        format=plan.sheet.format,
        account_ids=plan.account_ids,
        added_count=len(added),
        changed_count=len(changed),
        unchanged_count=plan.count("unchanged"),
        skipped_count=plan.skipped_count,
        rejected_count=len(plan.read.rejected),
        before={"added_ids": [valuation.id for valuation in added], "changed": changed},
    )
    db.add(record)
    db.flush()
    _resync(db, user.id, record.account_ids)
    return record


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def can_undo(record: ValuationImport, now: datetime | None = None) -> bool:
    return record.undone_at is None and (now or _now()) - record.imported_at <= UNDO_WINDOW


def has_later_import(db: Session, record: ValuationImport) -> bool:
    """Whether a later spreadsheet import that wrote to one of the same accounts is still in
    place: undoing this one first would overwrite what that one did."""
    accounts = set(record.account_ids)
    later = db.query(ValuationImport).filter(
        ValuationImport.user_id == record.user_id,
        ValuationImport.id > record.id,
        ValuationImport.undone_at.is_(None),
    )
    return any(accounts & set(other.account_ids) for other in later)


def undo_valuations(db: Session, record: ValuationImport) -> None:
    """Put the valuations back as they were before the import: those it added go, those it changed
    get their value back, edited since or not. One deleted since stays deleted."""
    accounts = set(record.account_ids)
    for valuation_id in record.before["added_ids"]:
        valuation = db.get(Valuation, valuation_id)
        if valuation is not None and valuation.account_id in accounts:
            db.delete(valuation)
    for saved in record.before["changed"]:
        valuation = db.get(Valuation, saved["id"])
        if valuation is None or valuation.account_id not in accounts:
            continue
        valuation.value = Decimal(saved["value"])
        valuation.note = saved["note"]
        valuation.fully_priced = saved["fully_priced"]
    record.undone_at = _now()
    db.flush()
    _resync(db, record.user_id, record.account_ids)


# --- The remembered layout ---------------------------------------------------------------------


def save_layout(db: Session, user: User, layout: ValuationLayout) -> None:
    saved = db.query(ValuationSheetLayout).filter(ValuationSheetLayout.user_id == user.id).one_or_none()
    if saved is None:
        db.add(ValuationSheetLayout(user_id=user.id, settings=layout.model_dump()))
    else:
        saved.settings = layout.model_dump()
    db.flush()


def saved_layout(db: Session, user: User, accounts: dict[int, Account]) -> ValuationLayout | None:
    """The user's last layout. A mapping to an account that's no longer theirs is dropped, so the
    user maps that name again; a layout saved by an older version with different rules is
    dropped altogether."""
    saved = db.query(ValuationSheetLayout).filter(ValuationSheetLayout.user_id == user.id).one_or_none()
    if saved is None:
        return None
    try:
        layout = ValuationLayout.model_validate(saved.settings)
    except ValueError:
        return None
    kept = {label: account_id for label, account_id in layout.accounts.items() if account_id is None or account_id in accounts}
    return layout.model_copy(update={"accounts": kept})
