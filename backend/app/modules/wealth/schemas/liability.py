from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.wealth.models.currency import Currency
from app.modules.wealth.models.liability import LiabilityType


class LiabilityBase(BaseModel):
    name: str
    type: LiabilityType
    currency: Currency = Currency.EUR
    initial_amount: Decimal = Field(ge=0)
    remaining_amount: Decimal = Field(ge=0)
    monthly_payment: Decimal | None = Field(default=None, ge=0)
    interest_rate: Decimal | None = Field(default=None, ge=0)
    start_date: date | None = None
    end_date: date | None = None
    linked_account_id: int | None = Field(
        default=None, description="The account holding what the loan paid for (a flat, a car), if any"
    )


class LiabilityCreate(LiabilityBase):
    pass


class LiabilityUpdate(BaseModel):
    name: str | None = None
    type: LiabilityType | None = None
    currency: Currency | None = None
    initial_amount: Decimal | None = Field(default=None, ge=0)
    remaining_amount: Decimal | None = Field(default=None, ge=0)
    monthly_payment: Decimal | None = Field(default=None, ge=0)
    interest_rate: Decimal | None = Field(default=None, ge=0)
    start_date: date | None = None
    end_date: date | None = None
    linked_account_id: int | None = None


class LiabilityRead(LiabilityBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
