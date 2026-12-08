from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from app.modules.wealth.models import AccountType, SavingsKind
from app.modules.wealth.models.currency import Currency


class InvestmentRead(BaseModel):
    account_id: int
    account_name: str
    account_type: AccountType
    currency: Currency
    value: Decimal | None = Field(description="Latest valuation, in the account's currency")
    paid_in: Decimal | None = Field(description="Contributions linked to the account; null when none are linked yet")
    market: Decimal | None = Field(description="What the market added: value less paid in")


class InvestmentsRead(BaseModel):
    currency: str = Field(description="The reference currency of the totals")
    value: Decimal
    paid_in: Decimal
    market: Decimal
    counted: int = Field(description="Investment accounts with contributions, counted in the totals")
    unconverted: list[int] = Field(description="Accounts left out of the totals: no exchange rate for their currency")
    accounts: list[InvestmentRead]


class CeilingRead(BaseModel):
    account_id: int
    account_name: str
    account_type: AccountType
    savings_kind: SavingsKind | None
    ceiling: Decimal
    used: Decimal = Field(description="Deposits counted against the ceiling")
    left: Decimal
    ratio: Decimal
    basis: str = Field(description="contributions (PEA) or balance_less_interest (regulated savings)")
    balance: Decimal | None
    opened_at: date | None
    five_years: date | None = Field(description="A PEA's 5th anniversary; null for other wrappers")


class InsightsRead(BaseModel):
    investments: InvestmentsRead
    ceilings: list[CeilingRead]
