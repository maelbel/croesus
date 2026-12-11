"""What the cash flow app adds to Pulse (see app/platform/pulse.py)."""

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.modules.cashflow.models import (
    Recurring,
    RecurringKind,
    RecurringStatus,
    Transaction,
)
from app.modules.cashflow.services.ledger import (
    CASH_ACCOUNT_TYPES,
    account_reconciliation,
)
from app.modules.cashflow.services.recurring import PER_YEAR, recurring_views
from app.modules.cashflow.services.settings import low_balance_buffer
from app.modules.cashflow.services.transfers import not_spending_ids_select
from app.modules.cashflow.services.upcoming import upcoming
from app.modules.wealth.models import Account
from app.platform.pulse import PulseItem, PulseLevel, register_pulse_provider

APP_ID = "cashflow"
PRICE_CHANGE_RECENT = timedelta(days=60)


def _cash_accounts(db: Session, user_id: int) -> list[Account]:
    return (
        db.query(Account)
        .filter(Account.user_id == user_id, Account.type.in_(CASH_ACCOUNT_TYPES))
        .order_by(Account.name)
        .all()
    )


def _account_params(account: Account) -> dict:
    return {"account_id": account.id, "account_name": account.name, "currency": account.currency.value}


def low_balances(db: Session, user_id: int, on: date, accounts: list[Account]) -> list[PulseItem]:
    """A cash account projected to go below zero (alert) or below the buffer (warning) within
    the next 30 days."""
    buffer = low_balance_buffer(db, user_id)
    items = []
    for account in accounts:
        lowest = upcoming(db, user_id, account, on).lowest
        if lowest is None or lowest.balance >= buffer:
            continue
        items.append(
            PulseItem(
                id=f"low_balance:{account.id}",
                kind="low_balance",
                level=PulseLevel.ALERT if lowest.balance < 0 else PulseLevel.WARNING,
                params={**_account_params(account), "balance": lowest.balance, "date": lowest.date, "buffer": buffer},
            )
        )
    return items


def mismatches(db: Session, accounts: list[Account]) -> list[PulseItem]:
    """The ledger disagrees with the balance of the latest imported file."""
    items = []
    for account in accounts:
        result = account_reconciliation(db, account.id)
        if result.status != "mismatch":
            continue
        items.append(
            PulseItem(
                id=f"balance_mismatch:{account.id}",
                kind="balance_mismatch",
                level=PulseLevel.WARNING,
                params={
                    **_account_params(account),
                    "difference": result.difference,
                    "file_balance": result.file_balance,
                    "ledger_balance": result.ledger_balance,
                    "date": result.file_balance_date,
                },
            )
        )
    return items


def uncategorized(db: Session, user_id: int) -> list[PulseItem]:
    """Transactions waiting in the inbox (transfers to your own accounts need no category)."""
    count = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == user_id,
            Transaction.category_id.is_(None),
            Transaction.id.notin_(not_spending_ids_select(user_id)),
        )
        .count()
    )
    if not count:
        return []
    return [PulseItem(id="uncategorized", kind="uncategorized", level=PulseLevel.HINT, params={"count": count})]


def recurring_suggestions(db: Session, user_id: int) -> list[PulseItem]:
    count = (
        db.query(Recurring)
        .filter(Recurring.user_id == user_id, Recurring.status == RecurringStatus.SUGGESTED)
        .count()
    )
    if not count:
        return []
    return [
        PulseItem(id="recurring_suggestions", kind="recurring_suggestions", level=PulseLevel.HINT, params={"count": count})
    ]


def price_increases(db: Session, user_id: int, on: date, accounts: list[Account]) -> list[PulseItem]:
    """A confirmed bill whose amount went up in the last 60 days (saving more isn't a price rise)."""
    currencies = {account.id: account.currency.value for account in accounts}
    recurrings = (
        db.query(Recurring)
        .filter(
            Recurring.user_id == user_id,
            Recurring.status == RecurringStatus.CONFIRMED,
            Recurring.kind == RecurringKind.EXPENSE,
        )
        .all()
    )
    items = []
    for view in recurring_views(db, user_id, recurrings):
        change = view.last_price_change
        if view.savings or change is None or not change.went_up or change.date < on - PRICE_CHANGE_RECENT:
            continue
        recurring = view.recurring
        items.append(
            PulseItem(
                id=f"price_increase:{recurring.id}:{change.date.isoformat()}",
                kind="price_increase",
                level=PulseLevel.HINT,
                params={
                    "recurring_id": recurring.id,
                    "payee_id": recurring.payee_id,
                    "payee_name": view.payee_name,
                    "interval": recurring.interval.value,
                    "previous_amount": change.previous_amount,
                    "amount": change.amount,
                    "yearly_difference": (change.amount - change.previous_amount) * PER_YEAR[recurring.interval],
                    "date": change.date,
                    "currency": currencies.get(recurring.account_id),
                },
            )
        )
    return items


def cashflow_pulse(db: Session, user_id: int, on: date) -> list[PulseItem]:
    accounts = _cash_accounts(db, user_id)
    return [
        *low_balances(db, user_id, on, accounts),
        *mismatches(db, accounts),
        *uncategorized(db, user_id),
        *recurring_suggestions(db, user_id),
        *price_increases(db, user_id, on, accounts),
    ]


def register_pulse() -> None:
    register_pulse_provider(APP_ID, cashflow_pulse)
