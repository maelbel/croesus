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
    top_category_id: int | None = Field(default=None, description="The category most of its transactions have")
    six_month_total: Decimal = Field(
        default=Decimal(0), description="Net total over the last six months, the current one included"
    )
    labels: list[str] = Field(
        default_factory=list,
        description="The bank labels it was built from, without dates and card numbers, most frequent first (5 at most)",
    )
    rule_id: int | None = Field(default=None, description="The rule that gives its transactions their category")
    default_category_id: int | None = Field(default=None, description="That rule's category")


class MonthTotal(BaseModel):
    month: str  # "2026-03"
    total: Decimal


class PayeeDetail(PayeeRead):
    monthly: list[MonthTotal] = Field(description="Net total per month, oldest first, months with activity only")
    repaid_liability_ids: list[int] = Field(description="Loans its transactions repay")
    contribution_account_ids: list[int] = Field(description="Your accounts its transactions pay into")


class PayeeRef(BaseModel):
    id: int
    name: str


class PayeeDuplicate(BaseModel):
    """Two payees that look like the same one: `payee` would merge into `into`."""

    payee: PayeeRef
    label: str | None = Field(description="Its most frequent bank label, as the suggestion quotes it")
    transaction_count: int
    into: PayeeRef


class KeepSeparate(BaseModel):
    payee_id: int
    other_payee_id: int


class PayeeRename(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class PayeeMerge(BaseModel):
    """Fold this payee into another; its label then goes to that payee on future imports too."""

    into_payee_id: int
