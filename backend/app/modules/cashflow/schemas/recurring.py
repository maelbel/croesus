from datetime import date as DateValue
from decimal import Decimal

from pydantic import BaseModel, Field

from app.modules.cashflow.models.recurring import (
    RecurringInterval,
    RecurringKind,
    RecurringStatus,
)


class PriceChangeRead(BaseModel):
    date: DateValue = Field(description="The first payment at the new amount")
    previous_amount: Decimal
    amount: Decimal
    went_up: bool


class RecurringRead(BaseModel):
    """A recurring payment. Amounts are positive; `kind` says which way the money goes."""

    id: int
    account_id: int
    payee_id: int
    payee_name: str
    kind: RecurringKind
    savings: bool = Field(description="Money moved to your own accounts (a transfer or a contribution), not a bill")
    status: RecurringStatus
    interval: RecurringInterval
    anchor_day: int = Field(description="Weekday (0 = Monday) when weekly, else day of the month (1-31)")
    anchor_month: int | None = Field(description="Month (1-12), yearly only")
    amount: Decimal = Field(description="Expected amount: the latest payment's")
    monthly_amount: Decimal = Field(description="What it comes to per month")
    yearly_amount: Decimal = Field(description="What it comes to per year")
    next_date: DateValue
    last_paid: DateValue | None
    payment_dates: list[DateValue] = Field(description="Payments seen so far, oldest first")
    last_price_change: PriceChangeRead | None


class RecurringUpdate(BaseModel):
    """Any field left out keeps its value. Changing the interval needs a matching anchor."""

    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    interval: RecurringInterval | None = None
    anchor_day: int | None = Field(default=None, ge=0, le=31)
    anchor_month: int | None = Field(default=None, ge=1, le=12)


class Subscriptions(BaseModel):
    """Confirmed recurring expenses, with what they cost together."""

    items: list[RecurringRead]
    monthly_total: Decimal
    yearly_total: Decimal


class ExpectedPaymentRead(BaseModel):
    recurring_id: int
    payee_id: int
    payee_name: str
    kind: RecurringKind
    interval: RecurringInterval
    date: DateValue
    amount: Decimal = Field(description="Signed: money out is negative")


class ProjectedDayRead(BaseModel):
    date: DateValue
    balance: Decimal


class UpcomingRead(BaseModel):
    """The next 30 days on one cash account. Without a valuation to start from, `balance` is
    null and there's no projection, but the expected payments are still listed."""

    account_id: int
    today: DateValue
    balance: Decimal | None
    daily_spending: Decimal = Field(description="Usual day-to-day spending per day, taken off each day after today")
    payments: list[ExpectedPaymentRead]
    projection: list[ProjectedDayRead] = Field(description="End-of-day balance from today, 31 days")
    lowest: ProjectedDayRead | None
    next_income: DateValue | None
