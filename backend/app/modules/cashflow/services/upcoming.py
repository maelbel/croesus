"""What's coming on a cash account: the confirmed bills and income due in the next 30 days, and
the balance they lead to, day by day, with its lowest point.

The projection starts from today's balance (from the ledger), adds each expected payment on its
day, and takes off the account's usual day-to-day spending every day after today.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.cashflow.models.recurring import RecurringKind
from app.modules.cashflow.services.ledger import current_balance
from app.modules.cashflow.services.recurring import ExpectedPayment, expected_payments
from app.modules.cashflow.services.schedule import month_end
from app.modules.cashflow.services.spending import average_daily_spending
from app.modules.wealth.models import Account, AccountType

HORIZON = timedelta(days=30)


@dataclass(frozen=True)
class ProjectedDay:
    date: date
    balance: Decimal


@dataclass(frozen=True)
class Upcoming:
    account_id: int
    today: date
    balance: Decimal | None  # None: the account has no valuation to start from
    daily_spending: Decimal
    payments: list[ExpectedPayment]
    projection: list[ProjectedDay]  # empty without a balance
    next_income: date | None

    @property
    def lowest(self) -> ProjectedDay | None:
        """The lowest projected balance, the earliest day on a tie."""
        return min(self.projection, key=lambda day: day.balance, default=None)


def project(
    balance: Decimal, payments: list[ExpectedPayment], daily_spending: Decimal, start: date, end: date
) -> list[ProjectedDay]:
    by_day: dict[date, Decimal] = {}
    for payment in payments:
        by_day[payment.date] = by_day.get(payment.date, Decimal(0)) + payment.amount
    days = []
    day = start
    while day <= end:
        if day > start:
            balance -= daily_spending
        balance += by_day.get(day, Decimal(0))
        days.append(ProjectedDay(day, balance.quantize(Decimal("0.01"))))
        day += timedelta(days=1)
    return days


def upcoming(db: Session, user_id: int, account: Account, on: date) -> Upcoming:
    end = on + HORIZON
    payments = expected_payments(db, user_id, on, end, [account.id])
    balance = current_balance(db, account.id, on)
    daily = average_daily_spending(db, user_id, account.id, on)
    return Upcoming(
        account_id=account.id,
        today=on,
        balance=balance,
        daily_spending=daily,
        payments=payments,
        projection=project(balance, payments, daily, on, end) if balance is not None else [],
        next_income=next((p.date for p in payments if p.kind is RecurringKind.INCOME), None),
    )


PAYDAY_SEARCH = timedelta(days=62)


@dataclass(frozen=True)
class CashOutlook:
    """Checking accounts (in one currency) between today and the next income."""

    balance: Decimal | None  # None: none of them has a valuation to start from
    payday: date
    payday_is_income: bool  # False: no income expected, the month's end is used instead
    bills_before_payday: Decimal  # positive: confirmed bills due from today until the day before payday


def cash_outlook(db: Session, user_id: int, on: date, currency: str) -> CashOutlook:
    account_ids = [
        account_id
        for (account_id,) in db.query(Account.id).filter(
            Account.user_id == user_id, Account.type == AccountType.CHECKING, Account.currency == currency
        )
    ]
    payments = expected_payments(db, user_id, on, on + PAYDAY_SEARCH, account_ids)
    income = next((p.date for p in payments if p.kind is RecurringKind.INCOME), None)
    payday = income or month_end(on) + timedelta(days=1)
    balances = [b for b in (current_balance(db, account_id, on) for account_id in account_ids) if b is not None]
    return CashOutlook(
        balance=sum(balances, Decimal(0)) if balances else None,
        payday=payday,
        payday_is_income=income is not None,
        bills_before_payday=-sum(
            (p.amount for p in payments if p.kind is RecurringKind.EXPENSE and p.date < payday), Decimal(0)
        ),
    )
