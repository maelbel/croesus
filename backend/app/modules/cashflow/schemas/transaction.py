from datetime import date as DateValue
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.cashflow.models import CategorySource


class TransactionCreate(BaseModel):
    account_id: int
    date: DateValue
    amount: Decimal = Field(max_digits=14, decimal_places=2)
    label: str = Field(min_length=1, max_length=500)
    note: str | None = None
    category_id: int | None = None
    payee_id: int | None = None


class TransactionUpdate(BaseModel):
    """The account can't change: move a transaction by deleting and re-adding it. Setting
    `category_id` here counts as a choice by hand, which rules never override."""

    date: DateValue | None = None
    amount: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    label: str | None = Field(default=None, min_length=1, max_length=500)
    note: str | None = None
    category_id: int | None = None
    payee_id: int | None = None


class SplitPart(BaseModel):
    """One part of a split transaction: its category (none: uncategorized) and signed amount."""

    model_config = ConfigDict(from_attributes=True)

    category_id: int | None = None
    amount: Decimal = Field(max_digits=14, decimal_places=2)


class SplitUpdate(BaseModel):
    """A transaction's parts: at least two, each on the transaction's side of zero, adding up to
    its amount to the cent."""

    parts: list[SplitPart] = Field(min_length=2, max_length=50)


class TransactionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    date: DateValue
    amount: Decimal
    label: str
    label_clean: str
    note: str | None
    import_id: int | None
    category_id: int | None
    category_source: CategorySource | None
    payee_id: int | None
    transfer_with: int | None = Field(
        default=None, description="The other transaction of the transfer this one is part of"
    )
    contribution_to: int | None = Field(default=None, description="Investment account it was paid into")
    repayment_of: int | None = Field(default=None, description="Loan it repaid")
    recurring_of: int | None = Field(default=None, description="The recurring payment it's one of")
    splits: list[SplitPart] = Field(
        default_factory=list, description="Its parts when split across categories, largest first; empty otherwise"
    )
    created_at: datetime
