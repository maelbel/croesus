from datetime import date as DateValue
from decimal import Decimal

from pydantic import BaseModel, Field


class PayeeRead(BaseModel):
    """A payee with what it adds up to (transfers between your own accounts left out)."""

    id: int
    name: str
    transaction_count: int
    total: Decimal
    last_date: DateValue | None


class MonthTotal(BaseModel):
    month: str  # "2026-03"
    total: Decimal


class PayeeDetail(PayeeRead):
    monthly: list[MonthTotal] = Field(description="Net total per month, oldest first, months with activity only")
    top_category_id: int | None = Field(description="The category most of its transactions have")
    repaid_liability_ids: list[int] = Field(description="Loans its transactions repay")
    contribution_account_ids: list[int] = Field(description="Your accounts its transactions pay into")


class PayeeRename(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class PayeeMerge(BaseModel):
    """Fold this payee into another; its label then goes to that payee on future imports too."""

    into_payee_id: int
