from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.wealth.models.asset import AssetClass
from app.modules.wealth.services.position_import.statement import normalize_isin


def _isin(value: str | None) -> str | None:
    return normalize_isin(value) if value and value.strip() else None


class AssetBase(BaseModel):
    name: str
    symbol: str | None = None
    isin: str | None = Field(None, description="ISIN; position imports match holdings on it first")
    asset_class: AssetClass
    quantity: Decimal = Field(ge=0)
    unit_cost: Decimal = Field(ge=0)

    _check_isin = field_validator("isin")(_isin)


class AssetCreate(AssetBase):
    account_id: int


class AssetUpdate(BaseModel):
    name: str | None = None
    symbol: str | None = None
    isin: str | None = None
    asset_class: AssetClass | None = None
    quantity: Decimal | None = Field(default=None, ge=0)
    unit_cost: Decimal | None = Field(default=None, ge=0)

    _check_isin = field_validator("isin")(_isin)


class AssetRead(AssetBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    current_price: Decimal | None
    price_updated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PriceRefreshResult(BaseModel):
    updated: list[str]
    failed: list[str]
    skipped_no_symbol: int
