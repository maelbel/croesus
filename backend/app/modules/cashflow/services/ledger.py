"""A cash account's balance, derived from its ledger.

Transactions only give movements, so a balance needs a starting point: the account's nearest
manual valuation (before the day if there is one, else after it). The balance on any day is that
value plus the movements between the two dates. Without any manual valuation nothing is derived;
the import review then offers to save the file's own balance as one.

Derived valuations are tagged with LEDGER_VALUATION_NOTE and fully recomputed on every change.
Manual valuations are never modified, and a day that has one gets no derived entry.
"""

from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.ownership import scoped
from app.core.users import User
from app.modules.cashflow.models import Import, Transaction
from app.modules.wealth.models import Account, AccountType, Valuation
from app.modules.wealth.models.valuation import LEDGER_VALUATION_NOTE
from app.modules.wealth.services.holdings_valuation import AUTO_VALUATION_NOTE

CASH_ACCOUNT_TYPES = frozenset({AccountType.CHECKING, AccountType.REGULATED_SAVINGS})


def require_cash_account(db: Session, user: User, account_id: int) -> Account:
    """The user's account, which must be one that has a ledger (checking or savings)."""
    account = scoped(db, Account, user).filter(Account.id == account_id).first()
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if account.type not in CASH_ACCOUNT_TYPES:
        raise HTTPException(
            status_code=422, detail="Only checking and savings accounts have transactions."
        )
    return account


@dataclass(frozen=True)
class Anchor:
    date: date
    value: Decimal


class Movements:
    """A ledger's net movement per day, answering "sum of amounts up to day D" by bisection."""

    def __init__(self, rows: list[tuple[date, Decimal]]):
        per_day: dict[date, Decimal] = {}
        for day, amount in rows:
            per_day[day] = per_day.get(day, Decimal(0)) + amount
        self.days = sorted(per_day)
        self.cumulative: list[Decimal] = []
        total = Decimal(0)
        for day in self.days:
            total += per_day[day]
            self.cumulative.append(total)

    def up_to(self, day: date) -> Decimal:
        index = bisect_right(self.days, day)
        return self.cumulative[index - 1] if index else Decimal(0)


def manual_anchors(db: Session, account_id: int) -> list[Anchor]:
    """The account's own valuations (not derived by Croesus), oldest first; the latest entry
    wins when one day has several."""
    rows = (
        db.query(Valuation)
        .filter(
            Valuation.account_id == account_id,
            or_(Valuation.note.is_(None), Valuation.note.notin_([LEDGER_VALUATION_NOTE, AUTO_VALUATION_NOTE])),
        )
        .order_by(Valuation.date, Valuation.id)
        .all()
    )
    by_day = {row.date: row.value for row in rows}
    return [Anchor(day, value) for day, value in sorted(by_day.items())]


def balance_on(day: date, anchors: list[Anchor], movements: Movements) -> Decimal | None:
    if not anchors:
        return None
    before = [anchor for anchor in anchors if anchor.date <= day]
    anchor = before[-1] if before else anchors[0]
    return anchor.value + movements.up_to(day) - movements.up_to(anchor.date)


def ledger_movements(db: Session, account_id: int) -> list[tuple[date, Decimal]]:
    return [
        (row.date, row.amount)
        for row in db.query(Transaction.date, Transaction.amount).filter(Transaction.account_id == account_id)
    ]


def current_balance(db: Session, account_id: int, day: date) -> Decimal | None:
    """The account's balance at the end of `day`, from its ledger; None without any manual
    valuation to start from."""
    return balance_on(day, manual_anchors(db, account_id), Movements(ledger_movements(db, account_id)))


def sync_ledger_valuations(db: Session, account_id: int) -> None:
    """Recompute the account's derived valuations: one per day with transactions, unless that
    day has a valuation of its own."""
    account = db.get(Account, account_id)
    if account is None or account.type not in CASH_ACCOUNT_TYPES:
        return
    db.query(Valuation).filter(
        Valuation.account_id == account_id, Valuation.note == LEDGER_VALUATION_NOTE
    ).delete(synchronize_session=False)

    anchors = manual_anchors(db, account_id)
    rows = ledger_movements(db, account_id)
    if not anchors or not rows:
        db.flush()
        return

    taken_days = {row[0] for row in db.query(Valuation.date).filter(Valuation.account_id == account_id)}
    movements = Movements(rows)
    for day in movements.days:
        if day in taken_days:
            continue
        db.add(
            Valuation(
                user_id=account.user_id,
                account_id=account_id,
                date=day,
                value=balance_on(day, anchors, movements),
                note=LEDGER_VALUATION_NOTE,
                fully_priced=True,
            )
        )
    db.flush()


@dataclass(frozen=True)
class Reconciliation:
    status: str  # "matched" | "mismatch" | "no_anchor" | "no_file_balance"
    file_balance: Decimal | None = None
    file_balance_date: date | None = None
    ledger_balance: Decimal | None = None
    difference: Decimal | None = None
    import_id: int | None = None
    # Whether the account has a manual valuation to start its ledger from. Without one no balance
    # is derived, whatever the status (a file without a balance can't offer one either).
    has_anchor: bool = False


def reconcile(
    file_balance: Decimal | None,
    file_balance_date: date | None,
    anchors: list[Anchor],
    movements: Movements,
    import_id: int | None = None,
) -> Reconciliation:
    """Compare a bank file's closing balance with what the ledger says for that day. Only ever
    reports a difference; nothing is corrected."""
    has_anchor = bool(anchors)
    if file_balance is None or file_balance_date is None:
        return Reconciliation(status="no_file_balance", has_anchor=has_anchor)
    ledger = balance_on(file_balance_date, anchors, movements)
    if ledger is None:
        return Reconciliation(
            status="no_anchor", file_balance=file_balance, file_balance_date=file_balance_date, import_id=import_id
        )
    difference = file_balance - ledger
    return Reconciliation(
        status="matched" if difference == 0 else "mismatch",
        file_balance=file_balance,
        file_balance_date=file_balance_date,
        ledger_balance=ledger,
        difference=difference,
        import_id=import_id,
        has_anchor=has_anchor,
    )


def account_reconciliation(db: Session, account_id: int) -> Reconciliation:
    """The account's current state against the most recent imported file that had a balance (an
    undone import's file no longer describes the account)."""
    latest = (
        db.query(Import)
        .filter(Import.account_id == account_id, Import.balance.isnot(None), Import.undone_at.is_(None))
        .order_by(Import.imported_at.desc(), Import.id.desc())
        .first()
    )
    if latest is None:
        return Reconciliation(status="no_file_balance", has_anchor=bool(manual_anchors(db, account_id)))
    return reconcile(
        latest.balance,
        latest.balance_date,
        manual_anchors(db, account_id),
        Movements(ledger_movements(db, account_id)),
        import_id=latest.id,
    )
