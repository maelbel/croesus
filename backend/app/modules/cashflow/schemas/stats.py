from datetime import date as DateValue
from decimal import Decimal

from pydantic import BaseModel, Field


class MonthStatsRead(BaseModel):
    month: DateValue = Field(description="The month's first day")
    income: Decimal
    spending: Decimal = Field(description="Money out, positive")
    net: Decimal
    savings_rate: Decimal | None = Field(description="Share of the income kept, 0-1; null without income")


class MonthlyStats(BaseModel):
    """Income and spending on the cash accounts in the reference currency, transfers and
    contributions to your own accounts excluded. The current month comes last and is still
    running, so averages are over the complete months before it."""

    currency: str
    months: list[MonthStatsRead]
    average_income: Decimal | None = Field(description="Over the complete months; null when there are none")
    average_spending: Decimal | None = Field(description="Over the complete months; null when there are none")


class CategorySpendingRead(BaseModel):
    category_id: int | None = Field(description="A top-level category, subcategories rolled up; null: uncategorized")
    amount: Decimal


class SpendingByCategory(BaseModel):
    currency: str
    month: DateValue
    total: Decimal
    categories: list[CategorySpendingRead] = Field(description="Largest first")


class CategoryTotalRead(BaseModel):
    category_id: int | None = Field(description="A category as it is, subcategories not rolled up; null: uncategorized")
    total: Decimal = Field(description="Net: money in minus money out")


class CategoryTotals(BaseModel):
    """Each category's net total over the month, on the same transactions as the monthly stats."""

    currency: str
    month: DateValue
    categories: list[CategoryTotalRead] = Field(description="Categories with transactions this month only")


class CashflowSettingsRead(BaseModel):
    low_balance_buffer: Decimal


class CashflowSettingsUpdate(BaseModel):
    low_balance_buffer: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
