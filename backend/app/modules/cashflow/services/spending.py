"""Day-to-day spending: money going out that isn't a bill, a loan repayment or money moved to
your own accounts. It's what "left to spend" and the projected balance's daily pace are made of.
"""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, or_, select, union
from sqlalchemy.orm import Session

from app.modules.cashflow.models import Transaction
from app.modules.cashflow.services.allocations import REPAYMENT
from app.modules.cashflow.services.recurring import confirmed_payment_ids_select
from app.modules.cashflow.services.splits import category_lines
from app.modules.cashflow.services.transfers import not_spending_selects
from app.platform.links import Link

AVERAGE_OVER = timedelta(days=90)


def not_day_to_day_ids_select(user_id: int):
    """Transfers and contributions to your own accounts, loan repayments, and payments of
    confirmed recurring items, as one flat UNION (see not_spending_selects)."""
    return union(
        *not_spending_selects(user_id),
        select(Link.source_id).where(Link.user_id == user_id, Link.kind == REPAYMENT, Link.source_type == "transaction"),
        confirmed_payment_ids_select(user_id),
    )


def day_to_day_spending(
    db: Session,
    user_id: int,
    start: date,
    end: date,
    account_ids: list[int] | None = None,
    excluded_category_ids: set[int] | None = None,
) -> Decimal:
    """Money out in [start, end) (a positive figure), optionally on some accounts only and
    outside some categories. Money in is never subtracted: refunds only count back inside an
    envelope's own categories."""
    query = db.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
        Transaction.user_id == user_id,
        Transaction.amount < 0,
        Transaction.date >= start,
        Transaction.date < end,
        Transaction.id.notin_(not_day_to_day_ids_select(user_id)),
    )
    if account_ids is not None:
        query = query.filter(Transaction.account_id.in_(account_ids))
    if excluded_category_ids:
        # By category line: only a split transaction's parts outside these categories count.
        lines = category_lines(user_id)
        query = db.query(func.coalesce(func.sum(lines.c.amount), 0)).filter(
            lines.c.amount < 0,
            lines.c.date >= start,
            lines.c.date < end,
            lines.c.transaction_id.notin_(not_day_to_day_ids_select(user_id)),
            or_(lines.c.category_id.is_(None), lines.c.category_id.notin_(excluded_category_ids)),
        )
        if account_ids is not None:
            query = query.filter(lines.c.account_id.in_(account_ids))
    return -Decimal(query.scalar()).quantize(Decimal("0.01"))


def average_daily_spending(db: Session, user_id: int, account_id: int, on: date) -> Decimal:
    """The account's usual day-to-day spending per day, over the last 90 days (or since its
    first transaction, when that's more recent)."""
    first = db.query(func.min(Transaction.date)).filter(Transaction.account_id == account_id).scalar()
    if first is None or first > on:
        return Decimal(0)
    days = min(AVERAGE_OVER.days, (on - first).days + 1)
    spent = day_to_day_spending(db, user_id, on - timedelta(days=days - 1), on + timedelta(days=1), [account_id])
    return (spent / days).quantize(Decimal("0.01"))
