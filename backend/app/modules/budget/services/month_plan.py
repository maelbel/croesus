"""Planned amounts, month by month.

Each envelope, and "everything else", has a planned amount per month (budget_month_plans). A
month without its own row uses the latest earlier one, so a new month starts from the previous
month's plan without any typing; an envelope never planned at all falls back to its
`target_amount`, and "everything else" to the budget settings.

`Envelope.target_amount` and `BudgetSettings.everything_else_monthly` are kept equal to the
current month's plan: writing one writes the other.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.budget.models import BudgetSettings, Envelope, MonthPlan


def first_of_month(day: date) -> date:
    return day.replace(day=1)


def add_months(month: date, count: int) -> date:
    index = month.year * 12 + month.month - 1 + count
    return date(index // 12, index % 12 + 1, 1)


def everything_else_setting(db: Session, user_id: int) -> Decimal | None:
    settings = db.query(BudgetSettings).filter(BudgetSettings.user_id == user_id).one_or_none()
    return settings.everything_else_monthly if settings else None


@dataclass(frozen=True)
class PlannedAmounts:
    month: date
    by_envelope: dict[int, Decimal | None] = field(default_factory=dict)
    everything_else: Decimal | None = None

    def of(self, envelope: Envelope) -> Decimal | None:
        return self.by_envelope.get(envelope.id, envelope.target_amount)


def planned_amounts(db: Session, user_id: int, month: date) -> PlannedAmounts:
    """Every envelope's (and everything else's) planned amount for `month`."""
    rows = (
        db.query(MonthPlan.envelope_id, MonthPlan.planned)
        .filter(MonthPlan.user_id == user_id, MonthPlan.month <= month)
        .order_by(MonthPlan.month, MonthPlan.id)
    )
    latest: dict[int | None, Decimal | None] = {}
    for envelope_id, planned in rows:
        latest[envelope_id] = planned  # a later month replaces an earlier one
    everything_else = latest.pop(None) if None in latest else everything_else_setting(db, user_id)
    return PlannedAmounts(month, latest, everything_else)


def set_planned(
    db: Session, user_id: int, month: date, envelope: Envelope | None, planned: Decimal | None, current_month: date
) -> None:
    """Plan `planned` for an envelope (None: everything else) in `month`. In the current month,
    the envelope's target (or the everything-else setting) follows."""
    envelope_id = envelope.id if envelope else None
    same_line = MonthPlan.envelope_id.is_(None) if envelope_id is None else MonthPlan.envelope_id == envelope_id
    row = db.query(MonthPlan).filter(MonthPlan.user_id == user_id, MonthPlan.month == month, same_line).one_or_none()
    if row is None:
        db.add(MonthPlan(user_id=user_id, envelope_id=envelope_id, month=month, planned=planned))
    else:
        row.planned = planned
    if month != current_month:
        return
    if envelope is not None:
        envelope.target_amount = planned
        return
    settings = db.query(BudgetSettings).filter(BudgetSettings.user_id == user_id).one_or_none()
    if settings is None:
        settings = BudgetSettings(user_id=user_id)
        db.add(settings)
    settings.everything_else_monthly = planned


def remove_plans_of(db: Session, user_id: int, envelope_id: int) -> None:
    """An envelope's plans, every month: deleted with it (SQLite doesn't enforce the cascade)."""
    db.query(MonthPlan).filter(MonthPlan.user_id == user_id, MonthPlan.envelope_id == envelope_id).delete(
        synchronize_session=False
    )
