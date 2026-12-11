"""One month of recurring payments: what's expected, and whether it has happened yet.

Every due date of a confirmed recurring item in the month, on the accounts in one currency, is
**done** when one of its payments landed within the schedule's tolerance of that date (each
payment settles one due date), and **due** otherwise. A done item carries what was actually paid,
a due one the expected amount. Income moved from your own accounts is never listed: only its
outgoing half is, as savings.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.cashflow.models import Payee
from app.modules.cashflow.models.recurring import (
    Recurring,
    RecurringKind,
    RecurringStatus,
)
from app.modules.cashflow.services.recurring import (
    between_own_accounts,
    payments_of,
    schedule_of,
)
from app.modules.wealth.models import Account


@dataclass(frozen=True)
class ScheduledPayment:
    recurring_id: int
    payee_name: str
    kind: RecurringKind
    savings: bool  # money moved to your own accounts
    due: date
    amount: Decimal  # positive: paid when done, expected otherwise
    paid_on: date | None  # None: still due

    @property
    def done(self) -> bool:
        return self.paid_on is not None


def _settle(due_dates: list[date], payments: list[tuple[date, Decimal]], tolerance: timedelta):
    """(due date, the payment settling it or None) for each due date; a payment settles one only."""
    unused = list(payments)
    for due in due_dates:
        payment = next((p for p in unused if abs(p[0] - due) <= tolerance), None)
        if payment is not None:
            unused.remove(payment)
        yield due, payment


def month_schedule(db: Session, user_id: int, start: date, end: date, currency: str) -> list[ScheduledPayment]:
    """Confirmed recurring payments due in [start, end) on accounts in `currency`, by date."""
    rows = (
        db.query(Recurring, Payee.name)
        .join(Payee, Payee.id == Recurring.payee_id)
        .join(Account, Account.id == Recurring.account_id)
        .filter(
            Recurring.user_id == user_id,
            Recurring.status == RecurringStatus.CONFIRMED,
            Account.currency == currency,
        )
        .all()
    )
    ids = [recurring.id for recurring, _ in rows]
    history = payments_of(db, user_id, ids)
    own_accounts = between_own_accounts(db, user_id, ids)
    scheduled = []
    for recurring, payee_name in rows:
        savings = recurring.id in own_accounts
        if savings and recurring.kind is RecurringKind.INCOME:
            continue
        schedule = schedule_of(recurring)
        # The first payment may land a few days after its due date: start that much earlier.
        due_dates = schedule.between(max(start, recurring.start_date - schedule.tolerance), end - timedelta(days=1))
        for due, payment in _settle(due_dates, history.get(recurring.id, []), schedule.tolerance):
            scheduled.append(
                ScheduledPayment(
                    recurring_id=recurring.id,
                    payee_name=payee_name,
                    kind=recurring.kind,
                    savings=savings,
                    due=due,
                    amount=abs(payment[1]) if payment else recurring.amount,
                    paid_on=payment[0] if payment else None,
                )
            )
    return sorted(scheduled, key=lambda p: (p.due, p.payee_name.lower()))
