"""Envelopes filled by categories.

An envelope can be linked to cash flow categories (stored as links: envelope → category, kind
"fills_from"). A linked envelope's amount is what's left of this month's planned amount (its target):

    planned − this month's net spending in its categories (and their subcategories)

over every account. Refunds count back, so it can grow again; overspending makes it negative.
It's computed whenever envelopes are read, never stored, so it always follows edits, deletes and
re-categorization, and starts over on the 1st of each month. Unlinked envelopes keep the amount
typed by hand, exactly as before.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.users import User
from app.modules.budget.models.envelope import Envelope
from app.modules.budget.services.month_plan import planned_amounts
from app.modules.cashflow.models import Transaction
from app.modules.cashflow.services.categories import require_category, with_children
from app.modules.cashflow.services.splits import category_lines
from app.modules.cashflow.services.transfers import not_spending_ids_select
from app.platform.links import Link, LinkOrigin, add_link

FILLS_FROM = "fills_from"


def month_bounds(today: date | None = None) -> tuple[date, date]:
    """[first day of this month, first day of next month)."""
    today = today or datetime.now(UTC).date()
    start = today.replace(day=1)
    end = start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)
    return start, end


def linked_categories(db: Session, user_id: int, envelope_ids: list[int]) -> dict[int, list[int]]:
    """Each envelope's linked category ids (envelopes without any are absent)."""
    if not envelope_ids:
        return {}
    rows = (
        db.query(Link.source_id, Link.target_id)
        .filter(
            Link.user_id == user_id,
            Link.kind == FILLS_FROM,
            Link.source_type == "envelope",
            Link.target_type == "category",
            Link.source_id.in_(envelope_ids),
        )
        .order_by(Link.target_id)
    )
    mapping: dict[int, list[int]] = {}
    for envelope_id, category_id in rows:
        mapping.setdefault(envelope_id, []).append(category_id)
    return mapping


def set_linked_categories(db: Session, user: User, envelope: Envelope, category_ids: list[int]) -> None:
    for category_id in category_ids:
        require_category(db, user, category_id)
    db.query(Link).filter(
        Link.user_id == user.id,
        Link.kind == FILLS_FROM,
        Link.source_type == "envelope",
        Link.source_id == envelope.id,
    ).delete(synchronize_session=False)
    for category_id in sorted(set(category_ids)):
        add_link(db, user.id, ("envelope", envelope.id), ("category", category_id), FILLS_FROM, LinkOrigin.USER)


def _month_lines(db: Session, user_id: int, category_ids: list[int], today: date | None):
    """This month's category lines (a split transaction's parts, any other transaction whole) in
    these categories and their subcategories; transfers and contributions to your own accounts
    excluded (moving money is never spending)."""
    start, end = month_bounds(today)
    lines = category_lines(user_id)
    return lines, (
        lines.c.category_id.in_(with_children(db, user_id, set(category_ids))),
        lines.c.date >= start,
        lines.c.date < end,
        lines.c.transaction_id.notin_(not_spending_ids_select(user_id)),
    )


def spent_this_month(db: Session, user_id: int, category_ids: list[int], today: date | None = None) -> Decimal:
    """Net spending (money out minus refunds) this month in these categories. A split
    transaction counts only its parts in them."""
    lines, conditions = _month_lines(db, user_id, category_ids, today)
    total = db.query(func.coalesce(func.sum(lines.c.amount), 0)).filter(*conditions).scalar()
    return -Decimal(total).quantize(Decimal("0.01"))


def transactions_this_month(
    db: Session, user_id: int, category_ids: list[int], today: date | None = None
) -> list[Transaction]:
    """The transactions spent_this_month adds up, newest first."""
    if not category_ids:
        return []
    lines, conditions = _month_lines(db, user_id, category_ids, today)
    in_envelope = db.query(lines.c.transaction_id).filter(*conditions)
    return (
        db.query(Transaction)
        .filter(Transaction.user_id == user_id, Transaction.id.in_(in_envelope))
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .all()
    )


def spending_by_month(
    db: Session, user_id: int, category_ids: list[int], months: int, today: date | None = None
) -> list[tuple[date, Decimal]]:
    """What spent_this_month gives for each of the last `months` months (this one last), as
    (first day of the month, spending): the same calculation, month by month."""
    start, _ = month_bounds(today)
    firsts = []
    for _ in range(months):
        firsts.append(start)
        start = (start - timedelta(days=1)).replace(day=1)
    return [(first, spent_this_month(db, user_id, category_ids, first)) for first in reversed(firsts)]


@dataclass(frozen=True)
class EnvelopeView:
    envelope: Envelope
    target: Decimal | None  # this month's planned amount (see services/month_plan.py)
    category_ids: list[int]
    current_amount: Decimal
    spent_this_month: Decimal | None

    @property
    def linked(self) -> bool:
        return bool(self.category_ids)


def envelope_views(db: Session, user_id: int, envelopes: list[Envelope], today: date | None = None) -> list[EnvelopeView]:
    mapping = linked_categories(db, user_id, [e.id for e in envelopes])
    plans = planned_amounts(db, user_id, month_bounds(today)[0])
    views = []
    for envelope in envelopes:
        category_ids = mapping.get(envelope.id, [])
        target = plans.of(envelope)
        if category_ids:
            spent = spent_this_month(db, user_id, category_ids, today)
            views.append(EnvelopeView(envelope, target, category_ids, (target or Decimal(0)) - spent, spent))
        else:
            views.append(EnvelopeView(envelope, target, [], envelope.current_amount, None))
    return views
