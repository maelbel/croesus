from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from app.modules.insights.models import BenchmarkKind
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


class BenchmarkChoice(BaseModel):
    kind: BenchmarkKind = Field(description="index (one of the offered indexes), symbol (any Yahoo Finance symbol) or rate")
    index: str | None = Field(default=None, description="For an index: cac40, sp500 or msci_world")
    symbol: str | None = Field(default=None, pattern=r"^[A-Za-z0-9.^=\-]{1,30}$", description="For a symbol")
    rate: Decimal | None = Field(default=None, ge=Decimal("-0.5"), le=Decimal("0.5"), description="For a rate: 0.05 is 5% a year")


class BenchmarkPointRead(BaseModel):
    date: date
    value: Decimal = Field(description="Your accounts, in the reference currency")
    paid_in: Decimal = Field(description="Paid in so far")
    benchmark: Decimal | None = Field(description="The same money on the same days in the benchmark; null when unavailable")


class BenchmarkAccountRead(BaseModel):
    account_id: int
    account_name: str
    account_type: AccountType


class BenchmarkRead(BaseModel):
    choice: BenchmarkChoice
    label: str = Field(description="The benchmark's name: an index's, the symbol, or empty for a rate")
    symbol: str | None = Field(description="The Yahoo Finance symbol compared with; null for a rate")
    currency: str = Field(description="The reference currency of every amount")
    account_id: int | None = Field(description="The account compared alone; null for all of them")
    accounts: list[BenchmarkAccountRead] = Field(description="Investment accounts with contributions, for the filter")
    since: date | None = Field(description="The first contribution; null when there is none")
    yearly: bool = Field(description="True: the returns are yearly rates (XIRR). False: under a year, total returns")
    yours: Decimal | None
    benchmark_return: Decimal | None
    gap: Decimal | None = Field(description="yours less benchmark_return")
    value: Decimal
    paid_in: Decimal = Field(description="Contributions, plus any opening value")
    opening: Decimal = Field(description="In paid_in: what the accounts were worth before their first linked contribution")
    benchmark_value: Decimal | None
    available: bool = Field(description="False when the benchmark's prices couldn't be fetched")
    points: list[BenchmarkPointRead]
