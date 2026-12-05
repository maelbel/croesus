from datetime import date as DateValue
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class BudgetSettingsRead(BaseModel):
    everything_else_monthly: Decimal | None = Field(
        description="Monthly budget for day-to-day spending outside envelopes filled by categories; null: not budgeted"
    )


class BudgetSettingsUpdate(BaseModel):
    everything_else_monthly: Decimal | None = Field(ge=0, max_digits=14, decimal_places=2)


class BudgetLineRead(BaseModel):
    envelope_id: int | None = Field(description="null: the \"everything else\" budget")
    name: str
    budget: Decimal
    spent: Decimal
    left: Decimal


class LeftToSpendRead(BaseModel):
    """What can still go on day-to-day spending until payday: the lower of what the budget
    allows and what the cash allows. A side that can't be worked out (nothing budgeted, no
    checking balance) is null and the other one is used."""

    today: DateValue
    currency: str
    payday: DateValue
    payday_is_income: bool = Field(description="false: no income expected, the 1st of next month is used")
    days_until_payday: int
    budget_total: Decimal | None
    spent: Decimal | None
    budget_left: Decimal | None
    balance: Decimal | None = Field(description="Checking accounts in `currency`, today")
    bills_before_payday: Decimal
    cash_left: Decimal | None
    left: Decimal | None
    limited_by: Literal["budget", "cash"] | None
    per_day: Decimal | None
    budget_used: Decimal | None = Field(description="Share of the budget spent, 0-1")
    month_elapsed: Decimal = Field(description="Share of the month gone, 0-1: the even-spending pace")
    lines: list[BudgetLineRead]
