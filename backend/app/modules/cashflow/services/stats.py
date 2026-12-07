"""Monthly income and spending, for the dashboard and Pulse.

Income is money in, spending money out, over the cash accounts in the reference currency.
Transfers and contributions to your own accounts are neither: moving money between your own
accounts isn't earning or spending it. Bills and loan repayments are spending. The savings rate
is what's left of the income: (income − spending) / income.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.cashflow.models import Category, Transaction
from app.modules.cashflow.services.ledger import CASH_ACCOUNT_TYPES
from app.modules.cashflow.services.splits import category_lines
from app.modules.cashflow.services.transfers import not_spending_ids_select
from app.modules.wealth.models import Account

CENT = Decimal("0.01")


def month_start(day: date) -> date:
    return day.replace(day=1)


def add_months(month: date, count: int) -> date:
    index = month.year * 12 + month.month - 1 + count
    return date(index // 12, index % 12 + 1, 1)


@dataclass(frozen=True)
class MonthStats:
    month: date  # its first day
    income: Decimal
    spending: Decimal  # positive

    @property
    def net(self) -> Decimal:
        return self.income - self.spending

    @property
    def savings_rate(self) -> Decimal | None:
        """Share of the income kept, 0-1 (negative when spending more than earning)."""
        return (self.net / self.income).quantize(Decimal("0.0001")) if self.income > 0 else None


def _scoped_accounts(db: Session, user_id: int):
    return db.query(Account.id).filter(
        Account.user_id == user_id,
        Account.type.in_(CASH_ACCOUNT_TYPES),
        Account.currency == get_settings().reference_currency,
    )


def _scoped_lines(db: Session, user_id: int, start: date, end: date):
    """_scope's transactions as category lines: a split transaction counts as its parts."""
    lines = category_lines(user_id)
    return lines, (
        lines.c.account_id.in_(_scoped_accounts(db, user_id)),
        lines.c.date >= start,
        lines.c.date < end,
        lines.c.transaction_id.notin_(not_spending_ids_select(user_id)),
    )


def _scope(db: Session, user_id: int, columns, start: date, end: date):
    """Cash accounts in the reference currency, [start, end), own-account moves excluded."""
    account_ids = _scoped_accounts(db, user_id)
    return db.query(*columns).filter(
        Transaction.user_id == user_id,
        Transaction.account_id.in_(account_ids),
        Transaction.date >= start,
        Transaction.date < end,
        Transaction.id.notin_(not_spending_ids_select(user_id)),
    )


def monthly_stats(db: Session, user_id: int, on: date, months: int) -> list[MonthStats]:
    """The last `months` months, the current one (still running) last."""
    first = add_months(month_start(on), -(months - 1))
    rows = _scope(db, user_id, (Transaction.date, Transaction.amount), first, add_months(month_start(on), 1))
    income: dict[date, Decimal] = {}
    spending: dict[date, Decimal] = {}
    for day, amount in rows:
        totals = income if amount > 0 else spending
        totals[month_start(day)] = totals.get(month_start(day), Decimal(0)) + abs(amount)
    stats = []
    for index in range(months):
        month = add_months(first, index)
        stats.append(
            MonthStats(month, income.get(month, Decimal(0)).quantize(CENT), spending.get(month, Decimal(0)).quantize(CENT))
        )
    return stats


@dataclass(frozen=True)
class CategorySpending:
    category_id: int | None  # a top-level category; None: uncategorized
    amount: Decimal  # positive


def spending_by_category(db: Session, user_id: int, month: date) -> list[CategorySpending]:
    """The month's spending (money out, as in monthly_stats) per top-level category,
    subcategories rolled up, largest first."""
    return spending_by_category_between(db, user_id, month, add_months(month, 1))


def spending_by_category_between(db: Session, user_id: int, start: date, end: date) -> list[CategorySpending]:
    """Spending per top-level category over [start, end), as spending_by_category."""
    parents = dict(db.query(Category.id, Category.parent_id).filter(Category.user_id == user_id).all())

    def top(category_id: int | None) -> int | None:
        while category_id is not None and parents.get(category_id) is not None:
            category_id = parents[category_id]
        return category_id

    lines, conditions = _scoped_lines(db, user_id, start, end)
    rows = (
        db.query(lines.c.category_id, func.sum(lines.c.amount))
        .filter(*conditions, lines.c.amount < 0)
        .group_by(lines.c.category_id)
        .all()
    )
    totals: dict[int | None, Decimal] = {}
    for category_id, amount in rows:
        key = top(category_id)
        totals[key] = totals.get(key, Decimal(0)) - Decimal(amount)
    return sorted(
        (CategorySpending(key, amount.quantize(CENT)) for key, amount in totals.items()),
        key=lambda line: line.amount,
        reverse=True,
    )


def net_by_category(db: Session, user_id: int, month: date) -> dict[int | None, Decimal]:
    """The month's net total (money in minus money out) per category, each subcategory on its
    own, not rolled up: what Categories & rules shows. Same scope as monthly_stats; a split
    transaction counts as its parts. Categories without any transaction are absent."""
    lines, conditions = _scoped_lines(db, user_id, month, add_months(month, 1))
    rows = db.query(lines.c.category_id, func.sum(lines.c.amount)).filter(*conditions).group_by(lines.c.category_id)
    return {category_id: Decimal(amount).quantize(CENT) for category_id, amount in rows}


@dataclass(frozen=True)
class MonthCategorySpending:
    month: date  # its first day
    count: int  # transactions
    amount: Decimal  # positive


def category_spending_by_month(
    db: Session, user_id: int, category_ids: set[int], start: date, end: date
) -> list[MonthCategorySpending]:
    """Spending (as in monthly_stats) in these categories over [start, end), month by month,
    oldest first, months without any included."""
    lines, conditions = _scoped_lines(db, user_id, start, end)
    rows = (
        db.query(lines.c.date, lines.c.amount)
        .filter(*conditions, lines.c.amount < 0, lines.c.category_id.in_(category_ids))
        .all()
    )
    totals: dict[date, tuple[int, Decimal]] = {}
    for day, amount in rows:
        count, total = totals.get(month_start(day), (0, Decimal(0)))
        totals[month_start(day)] = (count + 1, total - amount)
    months, month = [], month_start(start)
    while month < end:
        count, total = totals.get(month, (0, Decimal(0)))
        months.append(MonthCategorySpending(month, count, total.quantize(CENT)))
        month = add_months(month, 1)
    return months
