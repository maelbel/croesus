"""Left to spend: how much can still go on day-to-day spending until the next income.

Two limits, both shown, the lower one used:

- **Budget:** the flexible budget (targets of envelopes filled by categories, plus the
  "everything else" monthly budget) minus what's been spent against it this month.
- **Cash:** the checking accounts' balance minus the confirmed bills due before payday.

Bills (payments of confirmed recurring items), loan repayments, and money moved to your own
accounts are never spending, so they don't eat into "everything else". A linked envelope keeps
the same figures as on the Envelopes page.

Payday is the next confirmed recurring income on a checking account; without one, the 1st of
next month. Only checking accounts in the reference currency count toward the cash side.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.budget.models import BudgetSettings, Envelope
from app.modules.budget.services.linked_envelopes import envelope_views, month_bounds
from app.modules.cashflow.services.categories import with_children
from app.modules.cashflow.services.spending import day_to_day_spending
from app.modules.cashflow.services.upcoming import CashOutlook, cash_outlook

CENT = Decimal("0.01")


@dataclass(frozen=True)
class BudgetLine:
    envelope_id: int | None  # None: "everything else"
    name: str
    budget: Decimal
    spent: Decimal

    @property
    def left(self) -> Decimal:
        return self.budget - self.spent


@dataclass(frozen=True)
class LeftToSpend:
    today: date
    currency: str
    cash: CashOutlook
    lines: list[BudgetLine]  # empty: nothing budgeted

    @property
    def days_until_payday(self) -> int:
        return max(1, (self.cash.payday - self.today).days)

    @property
    def budget_total(self) -> Decimal | None:
        return sum((line.budget for line in self.lines), Decimal(0)) if self.lines else None

    @property
    def spent(self) -> Decimal | None:
        return sum((line.spent for line in self.lines), Decimal(0)) if self.lines else None

    @property
    def budget_left(self) -> Decimal | None:
        return self.budget_total - self.spent if self.lines else None

    @property
    def cash_left(self) -> Decimal | None:
        return self.cash.balance - self.cash.bills_before_payday if self.cash.balance is not None else None

    @property
    def limited_by(self) -> str | None:
        """"budget" or "cash": the side giving the lower figure (budget on a tie)."""
        if self.budget_left is None:
            return "cash" if self.cash_left is not None else None
        if self.cash_left is None:
            return "budget"
        return "cash" if self.cash_left < self.budget_left else "budget"

    @property
    def left(self) -> Decimal | None:
        return {"budget": self.budget_left, "cash": self.cash_left, None: None}[self.limited_by]

    @property
    def per_day(self) -> Decimal | None:
        return (self.left / self.days_until_payday).quantize(CENT) if self.left is not None else None

    @property
    def budget_used(self) -> Decimal | None:
        """Share of the flexible budget spent, 0-1 (more when over budget)."""
        if not self.budget_total:
            return None
        return (self.spent / self.budget_total).quantize(Decimal("0.0001"))

    @property
    def month_elapsed(self) -> Decimal:
        """Share of the month gone, today included, 0-1: the even-spending pace to compare with."""
        return (Decimal(self.today.day) / monthrange(self.today.year, self.today.month)[1]).quantize(Decimal("0.0001"))


def everything_else_budget(db: Session, user_id: int) -> Decimal | None:
    settings = db.query(BudgetSettings).filter(BudgetSettings.user_id == user_id).one_or_none()
    return settings.everything_else_monthly if settings else None


def left_to_spend(db: Session, user_id: int, on: date) -> LeftToSpend:
    envelopes = db.query(Envelope).filter(Envelope.user_id == user_id).order_by(Envelope.name).all()
    linked = [view for view in envelope_views(db, user_id, envelopes, on) if view.linked]
    lines = [
        BudgetLine(view.envelope.id, view.envelope.name, view.envelope.target_amount or Decimal(0), view.spent_this_month)
        for view in linked
    ]
    other_budget = everything_else_budget(db, user_id)
    if other_budget is not None:
        start, end = month_bounds(on)
        in_envelopes = with_children(db, user_id, {c for view in linked for c in view.category_ids})
        lines.append(
            BudgetLine(None, "Everything else", other_budget, day_to_day_spending(db, user_id, start, end, None, in_envelopes))
        )
    currency = get_settings().reference_currency
    return LeftToSpend(today=on, currency=currency, cash=cash_outlook(db, user_id, on, currency), lines=lines)
