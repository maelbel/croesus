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


class OperationsSummaryRead(BaseModel):
    """What the accounts with a broker history received and paid since their first operation, in
    the reference currency. Informational: it doesn't add up to the market effect."""

    since: date = Field(description="The earliest first operation of these accounts")
    income: Decimal = Field(description="Dividends and interest")
    realized_gains: Decimal
    fees: Decimal = Field(description="Fees, as a positive amount")
    accounts: list[int]
    unconverted: list[int] = Field(description="Accounts left out: no exchange rate for their currency")


class InvestmentsRead(BaseModel):
    currency: str = Field(description="The reference currency of the totals")
    value: Decimal
    paid_in: Decimal
    market: Decimal
    counted: int = Field(description="Investment accounts with contributions, counted in the totals")
    unconverted: list[int] = Field(description="Accounts left out of the totals: no exchange rate for their currency")
    accounts: list[InvestmentRead]
    operations: OperationsSummaryRead | None = Field(None, description="Null when no account has operations")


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


class WrapperRead(BaseModel):
    key: str = Field(description="livret_a, ldds, lep, pea, life_insurance or per")
    status: str = Field(description="opened (an account of its kind has money on it), empty, or missing")
    ceiling: Decimal | None = Field(description="Deposit ceiling; null for assurance-vie (none) and the PER (income-based)")
    income_tested: bool = Field(description="Only open under an income limit: eligibility is the user's to say")
    eligible: bool | None = Field(description="For an income-tested wrapper, what the user said; null otherwise")
    hidden: bool = Field(description="Marked \"Not for me\"")


class PerRules(BaseModel):
    income_share: Decimal = Field(description="Share of last year's work income that can be deducted")
    floor: Decimal
    cap: Decimal
    year: int = Field(description="The year of payments these figures apply to")


class WrappersRead(BaseModel):
    items: list[WrapperRead]
    per: PerRules


class WrapperChoices(BaseModel):
    lep_eligible: bool | None = None
    hidden: list[str] | None = Field(default=None, description="Every wrapper marked \"Not for me\", by key")


class ProjectionChoices(BaseModel):
    target: Decimal | None = Field(default=None, ge=0, description="The net worth to reach; null: none")
    saving: Decimal | None = Field(default=None, ge=0, description="Saved each month; null: the Cash flow average")
    rate: Decimal | None = Field(default=None, ge=Decimal("-0.1"), le=Decimal("0.2"),
                                 description="Yearly return, 0.03 is 3%; null: the default (3%)")


class ProjectionRead(ProjectionChoices):
    default_rate: Decimal = Field(description="The yearly return used when rate is null")


class CheckRead(BaseModel):
    app: str = Field(description="The app that raised it: insights, accounts or envelopes")
    id: str
    kind: str = Field(description="As in Pulse: holding_concentration, ceiling_near, emergency_fund_large…")
    level: str = Field(description="alert, warning or hint")
    params: dict[str, str | int | None] = Field(description="As in Pulse: amounts as decimal strings, dates as YYYY-MM-DD")


class InsightsRead(BaseModel):
    investments: InvestmentsRead
    ceilings: list[CeilingRead] | None = Field(description="Null in household scope: ceilings are per person")
    wrappers: WrappersRead | None = Field(description="Null in household scope: tax wrappers are per person")
    projection: ProjectionRead
    checks: list[CheckRead] = Field(description="The practice checks that apply, warnings first: Insights' Pulse items, stale valuations and overspent envelopes")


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
