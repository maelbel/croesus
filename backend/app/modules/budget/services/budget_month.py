"""A month's budget: where the month's money goes.

    expected income − fixed bills − planned savings = free to spend
    free to spend − spending budgets = not planned yet

Income, bills and savings are the confirmed recurring payments due that month (see
cashflow/services/month_schedule.py): what was paid once done, what's expected while due. The
spending budgets are one line per envelope filled by categories, plus "everything else", each
with its planned amount for the month (services/month_plan.py) and what was spent against it.

Past months are read-only; the current and the next month can be planned.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ownership import get_owned_or_404
from app.core.users import User
from app.modules.budget.models import Envelope
from app.modules.budget.services.linked_envelopes import envelope_views, month_bounds
from app.modules.budget.services.month_plan import (
    add_months,
    first_of_month,
    planned_amounts,
    set_planned,
)
from app.modules.cashflow.models.recurring import RecurringKind
from app.modules.cashflow.services.categories import with_children
from app.modules.cashflow.services.month_schedule import (
    ScheduledPayment,
    month_schedule,
)
from app.modules.cashflow.services.spending import day_to_day_spending

CENT = Decimal("0.01")
EVERYTHING_ELSE = "Everything else"
Timing = Literal["past", "current", "future"]


@dataclass(frozen=True)
class BudgetLine:
    envelope_id: int | None  # None: "everything else"
    name: str
    planned: Decimal | None  # None: not budgeted ("everything else" only)
    spent: Decimal

    @property
    def budget(self) -> Decimal:
        return self.planned or Decimal(0)

    @property
    def left(self) -> Decimal:
        return self.budget - self.spent


def budget_lines(db: Session, user_id: int, month: date) -> list[BudgetLine]:
    """The month's spending budgets: envelopes filled by categories (by name), then everything
    else, which is what's spent outside them that isn't a bill or money moved to your own accounts."""
    start, end = month_bounds(month)
    envelopes = db.query(Envelope).filter(Envelope.user_id == user_id).order_by(Envelope.name).all()
    linked = [view for view in envelope_views(db, user_id, envelopes, start) if view.linked]
    in_envelopes = with_children(db, user_id, {c for view in linked for c in view.category_ids})
    return [
        *(BudgetLine(view.envelope.id, view.envelope.name, view.target, view.spent_this_month) for view in linked),
        BudgetLine(
            None,
            EVERYTHING_ELSE,
            planned_amounts(db, user_id, start).everything_else,
            day_to_day_spending(db, user_id, start, end, None, in_envelopes),
        ),
    ]


def _total(amounts) -> Decimal:
    return sum(amounts, Decimal(0))


@dataclass(frozen=True)
class BudgetMonth:
    month: date  # first day
    today: date
    currency: str
    lines: list[BudgetLine]
    scheduled: list[ScheduledPayment]

    @property
    def timing(self) -> Timing:
        current = first_of_month(self.today)
        return "past" if self.month < current else "current" if self.month == current else "future"

    @property
    def editable(self) -> bool:
        return self.timing == "current" or self.month == add_months(first_of_month(self.today), 1)

    @property
    def income(self) -> list[ScheduledPayment]:
        return [p for p in self.scheduled if p.kind is RecurringKind.INCOME]

    @property
    def bills(self) -> list[ScheduledPayment]:
        return [p for p in self.scheduled if p.kind is RecurringKind.EXPENSE and not p.savings]

    @property
    def savings(self) -> list[ScheduledPayment]:
        return [p for p in self.scheduled if p.kind is RecurringKind.EXPENSE and p.savings]

    @property
    def expected_income(self) -> Decimal:
        return _total(p.amount for p in self.income)

    @property
    def fixed_bills(self) -> Decimal:
        return _total(p.amount for p in self.bills)

    @property
    def planned_savings(self) -> Decimal:
        return _total(p.amount for p in self.savings)

    @property
    def free(self) -> Decimal:
        """What's left for day-to-day spending once bills are paid and savings put aside."""
        return self.expected_income - self.fixed_bills - self.planned_savings

    @property
    def planned_total(self) -> Decimal:
        return _total(line.budget for line in self.lines)

    @property
    def not_planned(self) -> Decimal:
        """Negative: the spending budgets add up to more than the month can pay for."""
        return self.free - self.planned_total

    @property
    def spent(self) -> Decimal:
        return _total(line.spent for line in self.lines)

    @property
    def days_in_month(self) -> int:
        return monthrange(self.month.year, self.month.month)[1]

    @property
    def days_left(self) -> int:
        """Days still to spend in, today included."""
        return {"past": 0, "current": self.days_in_month - self.today.day + 1, "future": self.days_in_month}[self.timing]

    @property
    def month_elapsed(self) -> Decimal:
        """Share of the month gone, today included, 0-1: the even-spending pace."""
        gone = self.days_in_month - self.days_left + (1 if self.timing == "current" else 0)
        return (Decimal(gone) / self.days_in_month).quantize(Decimal("0.0001"))

    def left_per_day(self, line: BudgetLine) -> Decimal | None:
        """What the line allows per day for the rest of the month; None once the month is over."""
        if not self.days_left:
            return None
        return (max(line.left, Decimal(0)) / self.days_left).quantize(CENT)


def budget_month(db: Session, user_id: int, month: date, today: date) -> BudgetMonth:
    start, end = month_bounds(month)
    currency = get_settings().reference_currency
    return BudgetMonth(
        month=start,
        today=today,
        currency=currency,
        lines=budget_lines(db, user_id, start),
        scheduled=month_schedule(db, user_id, start, end, currency),
    )


# --- Planning ------------------------------------------------------------------------------

_READ_ONLY = "Past months can't be changed: only this month and the next one can be planned."
_NEEDS_AMOUNT = "An envelope filled by categories needs a planned amount."
_NOTHING_LEFT = "Everything the month can pay for is already planned."


def require_editable(plan: BudgetMonth) -> None:
    if not plan.editable:
        raise HTTPException(status_code=422, detail=_READ_ONLY)


def plan_lines(db: Session, user: User, plan: BudgetMonth, amounts: dict[int | None, Decimal | None]) -> None:
    """Set planned amounts, by envelope id (None: everything else)."""
    require_editable(plan)
    current = first_of_month(plan.today)
    for envelope_id, planned in amounts.items():
        envelope = None
        if envelope_id is not None:
            envelope = get_owned_or_404(db, Envelope, envelope_id, user, "Envelope")
            if planned is None:
                raise HTTPException(status_code=422, detail=_NEEDS_AMOUNT)
        set_planned(db, user.id, plan.month, envelope, planned, current)


def copy_previous_plan(db: Session, user: User, plan: BudgetMonth) -> None:
    """Plan every line as it was planned last month."""
    previous = planned_amounts(db, user.id, add_months(plan.month, -1))
    targets: dict[int | None, Decimal | None] = {
        line.envelope_id: previous.by_envelope.get(line.envelope_id, line.planned)
        for line in plan.lines
        if line.envelope_id is not None
    }
    targets[None] = previous.everything_else
    plan_lines(db, user, plan, targets)


def plan_from_last_spending(db: Session, user: User, plan: BudgetMonth) -> None:
    """Plan every line at what it spent last month (refunds can't make it negative)."""
    last_month = budget_lines(db, user.id, add_months(plan.month, -1))
    lines = {line.envelope_id for line in plan.lines}
    plan_lines(
        db, user, plan,
        {line.envelope_id: max(line.spent, Decimal(0)) for line in last_month if line.envelope_id in lines},
    )


def rest_to_everything_else(db: Session, user: User, plan: BudgetMonth) -> None:
    """Put what's not planned yet into "everything else"."""
    if plan.not_planned <= 0:
        raise HTTPException(status_code=422, detail=_NOTHING_LEFT)
    everything_else = next(line for line in plan.lines if line.envelope_id is None)
    plan_lines(db, user, plan, {None: everything_else.budget + plan.not_planned})
