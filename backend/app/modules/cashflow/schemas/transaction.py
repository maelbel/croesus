from datetime import date as DateValue
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class TransactionCreate(BaseModel):
    account_id: int
    date: DateValue
    amount: Decimal = Field(max_digits=14, decimal_places=2)
    label: str = Field(min_length=1, max_length=500)
    note: str | None = None


class TransactionUpdate(BaseModel):
    """The account can't change: move a transaction by deleting and re-adding it."""

    date: DateValue | None = None
    amount: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    label: str | None = Field(default=None, min_length=1, max_length=500)
    note: str | None = None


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
    created_at: datetime
