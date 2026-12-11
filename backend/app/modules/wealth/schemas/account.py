from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.wealth.models.account import AccountType, SavingsKind
from app.modules.wealth.models.currency import Currency


class AccountBase(BaseModel):
    name: str
    type: AccountType
    currency: Currency = Currency.EUR
    institution: str | None = None
    opened_at: date | None = None
    savings_kind: SavingsKind | None = None
    is_emergency_fund: bool = False
    emergency_fund_target: Decimal | None = None
    notes: str | None = None


class AccountCreate(AccountBase):
    pass


class AccountUpdate(BaseModel):
    name: str | None = None
    type: AccountType | None = None
    currency: Currency | None = None
    institution: str | None = None
    opened_at: date | None = None
    savings_kind: SavingsKind | None = None
    is_emergency_fund: bool | None = None
    emergency_fund_target: Decimal | None = None
    notes: str | None = None


class AccountRead(AccountBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    holdings_from_operations: bool = Field(
        False, description="Holdings are computed from the operations ledger; set via /derived-holdings"
    )
    created_at: datetime
    updated_at: datetime
