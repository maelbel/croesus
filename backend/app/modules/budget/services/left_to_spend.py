"""Left to spend: how much can still go on day-to-day spending until the next income.

Two limits, both shown, the lower one used:

- **Budget:** this month's spending budgets (envelopes filled by categories, plus "everything
  else"; see services/budget_month.py) minus what's been spent against them this month.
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
from app.modules.budget.services.budget_month import BudgetLine, budget_lines
from app.modules.budget.services.month_plan import first_of_month
from app.modules.cashflow.services.upcoming import CashOutlook, cash_outlook

CENT = Decimal("0.01")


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


def left_to_spend(db: Session, user_id: int, on: date) -> LeftToSpend:
    lines = [
        line
        for line in budget_lines(db, user_id, first_of_month(on))
        if line.envelope_id is not None or line.planned is not None  # "everything else" when budgeted
    ]
    currency = get_settings().reference_currency
    return LeftToSpend(today=on, currency=currency, cash=cash_outlook(db, user_id, on, currency), lines=lines)
