"""A loan's balance over time.

Manual entries are the user's own numbers and are never changed. Repayments (linked by the cash
flow app) are walked forward from the latest manual entry before them: each one reduces the
balance by its principal, i.e. the payment minus one month's interest at the loan's rate (the
whole payment when there's no rate), and writes a derived entry for that day. The loan's
`remaining_amount` always mirrors its latest entry, so current net worth and every existing screen
keep working unchanged.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.wealth.models.liability import Liability
from app.modules.wealth.models.liability_balance import (
    DERIVED_BALANCE_NOTE,
    LiabilityBalance,
)

CENT = Decimal("0.01")


def today() -> date:
    return datetime.now(UTC).date()


def record_manual_balance(db: Session, liability: Liability, amount: Decimal, on: date | None = None) -> None:
    """The user's own balance for a day (replacing their earlier entry for that same day)."""
    on = on or today()
    existing = (
        db.query(LiabilityBalance)
        .filter(
            LiabilityBalance.liability_id == liability.id,
            LiabilityBalance.date == on,
            (LiabilityBalance.note.is_(None)) | (LiabilityBalance.note != DERIVED_BALANCE_NOTE),
        )
        .first()
    )
    if existing is not None:
        existing.amount = amount
    else:
        db.add(LiabilityBalance(user_id=liability.user_id, liability_id=liability.id, date=on, amount=amount))
    db.flush()


def principal_of(payment: Decimal, balance: Decimal, annual_rate_percent: Decimal | None) -> Decimal:
    """The part of a payment that reduces the balance: the payment minus a month's interest,
    never negative and never more than what's left."""
    interest = (balance * (annual_rate_percent or 0) / 100 / 12).quantize(CENT) if balance > 0 else Decimal(0)
    return max(Decimal(0), min(balance, payment - interest))


def sync_liability_balances(db: Session, liability: Liability, repayments: list[tuple[date, Decimal]]) -> None:
    """Recompute the derived entries from `repayments` (date, positive amount paid), then mirror
    the latest entry into `remaining_amount`."""
    db.query(LiabilityBalance).filter(
        LiabilityBalance.liability_id == liability.id, LiabilityBalance.note == DERIVED_BALANCE_NOTE
    ).delete(synchronize_session=False)
    manual = (
        db.query(LiabilityBalance)
        .filter(LiabilityBalance.liability_id == liability.id)
        .order_by(LiabilityBalance.date, LiabilityBalance.id)
        .all()
    )
    manual_days = {entry.date for entry in manual}
    events = sorted(
        [(entry.date, 0, entry.amount) for entry in manual] + [(day, 1, amount) for day, amount in repayments]
    )
    balance: Decimal | None = None
    derived: dict[date, Decimal] = {}
    for day, kind, value in events:
        if kind == 0:  # a manual entry: the new starting point
            balance = value
        elif balance is not None:  # a repayment after a known balance
            balance -= principal_of(value, balance, liability.interest_rate)
            if day not in manual_days:
                derived[day] = balance
    for day, amount in derived.items():
        db.add(
            LiabilityBalance(
                user_id=liability.user_id, liability_id=liability.id, date=day, amount=amount, note=DERIVED_BALANCE_NOTE
            )
        )
    db.flush()
    mirror_latest_balance(db, liability)


def mirror_latest_balance(db: Session, liability: Liability) -> None:
    latest = (
        db.query(LiabilityBalance)
        .filter(LiabilityBalance.liability_id == liability.id)
        .order_by(LiabilityBalance.date.desc(), LiabilityBalance.id.desc())
        .first()
    )
    if latest is not None and liability.remaining_amount != latest.amount:
        liability.remaining_amount = latest.amount
        db.flush()


def balance_history(db: Session, liability_ids: list[int]) -> dict[int, list[tuple[date, Decimal]]]:
    """Each liability's entries, oldest first (latest entry of a day wins)."""
    rows = (
        db.query(LiabilityBalance.liability_id, LiabilityBalance.date, LiabilityBalance.amount)
        .filter(LiabilityBalance.liability_id.in_(liability_ids))
        .order_by(LiabilityBalance.date, LiabilityBalance.id)
    )
    history: dict[int, dict[date, Decimal]] = {}
    for liability_id, day, amount in rows:
        history.setdefault(liability_id, {})[day] = amount
    return {liability_id: sorted(days.items()) for liability_id, days in history.items()}


def balance_on(entries: list[tuple[date, Decimal]], day: date) -> Decimal:
    """The balance in effect on `day`: the latest entry on or before it, else the earliest one
    (nothing older is known)."""
    before = [amount for entry_day, amount in entries if entry_day <= day]
    return before[-1] if before else entries[0][1]
