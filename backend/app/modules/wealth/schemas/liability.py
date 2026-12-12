from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.wealth.models.currency import Currency
from app.modules.wealth.models.liability import LiabilityType
from app.modules.wealth.schemas.sharing import (
    OWNER_DESCRIPTION,
    READ_ONLY_DESCRIPTION,
    SHARED_DESCRIPTION,
    OwnerRead,
)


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
    shared: bool = Field(False, description=SHARED_DESCRIPTION)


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
    shared: bool | None = None


class LiabilityRead(LiabilityBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
    owner: OwnerRead | None = Field(None, description=OWNER_DESCRIPTION)
    read_only: bool = Field(False, description=READ_ONLY_DESCRIPTION)
