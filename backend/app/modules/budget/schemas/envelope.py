from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class EnvelopeBase(BaseModel):
    name: str
    target_amount: Decimal | None = Field(default=None, ge=0)
    current_amount: Decimal = Field(default=Decimal(0), ge=0)
    color: str | None = None
    icon: str | None = None


class EnvelopeCreate(EnvelopeBase):
    category_ids: list[int] = Field(
        default_factory=list,
        max_length=50,
        description="Cash flow categories that fill this envelope; needs a target. Empty: typed by hand.",
    )


class EnvelopeUpdate(BaseModel):
    name: str | None = None
    target_amount: Decimal | None = Field(default=None, ge=0)
    current_amount: Decimal | None = Field(default=None, ge=0)
    color: str | None = None
    icon: str | None = None
    category_ids: list[int] | None = Field(default=None, max_length=50)


class EnvelopeRead(BaseModel):
    """For a linked envelope (`linked`), `current_amount` is what's left of the target this month:
    target minus `spent_this_month` in its categories. It can be negative when overspent."""

    id: int
    name: str
    target_amount: Decimal | None
    current_amount: Decimal
    color: str | None
    icon: str | None
    category_ids: list[int]
    linked: bool
    spent_this_month: Decimal | None
    created_at: datetime
    updated_at: datetime


class EnvelopeMonth(BaseModel):
    month: date = Field(description="The month's first day")
    spent: Decimal = Field(description="Net spending in the envelope's categories, as spent_this_month counts it")
