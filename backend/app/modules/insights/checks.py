"""Practice checks: rule-based observations from data the app already has. Never advice.

- Concentration: one holding (a share, fund or coin, at its latest price) over a third of total assets
- Oversized emergency fund: the accounts marked as emergency fund cover over 12 months of spending
- Mortgage vs your return: a mortgage's rate above your investments' yearly return
- Behind the benchmark: your investments' yearly return over 2 points behind the chosen benchmark's
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.cashflow.services.stats import monthly_stats
from app.modules.insights import benchmark
from app.modules.insights.models import InsightsSettings
from app.modules.wealth.models import (
    Account,
    Asset,
    AssetClass,
    Liability,
    LiabilityType,
)
from app.modules.wealth.services import fx
from app.modules.wealth.services.holdings import Holdings
from app.modules.wealth.services.networth import (
    get_current_net_worth,
    latest_valuations,
)

CONCENTRATION_SHARE = Decimal(1) / 3
BENCHMARK_GAP = Decimal("0.02")  # two percentage points a year: below that, mostly noise and fees
EMERGENCY_FUND_MONTHS = Decimal(12)
HOLDING_CLASSES = (AssetClass.STOCK, AssetClass.ETF, AssetClass.FUND, AssetClass.CRYPTO)
SPENDING_MONTHS = 6
CENT = Decimal("0.01")


@dataclass
class Concentration:
    name: str
    symbol: str | None
    account_id: int  # where most of it is held
    value: Decimal
    total_assets: Decimal

    @property
    def share(self) -> Decimal:
        return self.value / self.total_assets


def concentrations(db: Session, holdings: Holdings) -> list[Concentration]:
    """Holdings over a third of total assets, largest first. A holding is a share, fund or coin with a
    price, summed across accounts by symbol (or by name without one); real estate and SCPI aren't."""
    reference = get_settings().reference_currency
    total_assets = get_current_net_worth(db, holdings, reference)["total_assets"]
    if total_assets <= 0:
        return []
    by_key: dict[str, Concentration] = {}
    biggest: dict[str, Decimal] = {}
    assets = (
        db.query(Asset).join(Account, Account.id == Asset.account_id)
        .filter(Asset.account_id.in_(holdings.account_ids), Asset.asset_class.in_(HOLDING_CLASSES), Asset.current_price.isnot(None))
        .all()
    )
    for asset in assets:
        try:
            value = fx.convert(db, asset.quantity * asset.current_price, asset.account.currency, reference)
        except fx.FxRateUnavailableError:
            continue
        key = (asset.symbol or asset.name).upper()
        held = by_key.get(key)
        if held is None:
            by_key[key] = Concentration(asset.name, asset.symbol, asset.account_id, value, total_assets)
            biggest[key] = value
        else:
            held.value += value
            if value > biggest[key]:
                held.account_id, biggest[key] = asset.account_id, value
    found = [h for h in by_key.values() if h.share > CONCENTRATION_SHARE]
    for h in found:
        h.value = h.value.quantize(CENT)
        h.total_assets = h.total_assets.quantize(CENT)
    return sorted(found, key=lambda h: h.value, reverse=True)


@dataclass
class EmergencyFund:
    balance: Decimal
    monthly_spending: Decimal
    accounts: list[str]

    @property
    def months(self) -> Decimal:
        return self.balance / self.monthly_spending


def average_spending(db: Session, user_id: int, on: date) -> Decimal | None:
    """Usual monthly spending: the last 6 complete months with any money in or out, as Cash flow does."""
    stats = monthly_stats(db, user_id, on, SPENDING_MONTHS + 1)
    complete = [m for m in stats[:-1] if m.income or m.spending]
    return (sum(m.spending for m in complete) / len(complete)).quantize(CENT) if complete else None


def emergency_fund_too_large(db: Session, holdings: Holdings, on: date) -> EmergencyFund | None:
    """The emergency fund, when it covers more than 12 months of usual spending."""
    accounts = (
        db.query(Account).filter(Account.id.in_(holdings.account_ids), Account.is_emergency_fund.is_(True)).order_by(Account.name).all()
    )
    if not accounts:
        return None
    spending = average_spending(db, holdings.user_id, on)
    if not spending or spending <= 0:
        return None
    reference = get_settings().reference_currency
    values = latest_valuations(db, holdings)
    balance = Decimal(0)
    for account in accounts:
        if account.id in values:
            try:
                balance += fx.convert(db, values[account.id].value, account.currency, reference)
            except fx.FxRateUnavailableError:
                continue
    fund = EmergencyFund(balance.quantize(CENT), spending, [a.name for a in accounts])
    return fund if fund.months > EMERGENCY_FUND_MONTHS else None


@dataclass
class MortgageAboveReturn:
    liability: Liability
    rate: Decimal  # the mortgage's, 0.0315 for 3.15%
    yours: Decimal  # your investments' yearly return
    since: date


def mortgages_above_return(db: Session, holdings: Holdings, on: date) -> list[MortgageAboveReturn]:
    """Mortgages whose rate is above your investments' yearly return. Only with a yearly return to
    compare with: a year or more of contributions."""
    mortgages = (
        db.query(Liability)
        .filter(Liability.id.in_(holdings.liability_ids), Liability.type == LiabilityType.MORTGAGE, Liability.interest_rate.isnot(None),
                Liability.remaining_amount > 0)
        .order_by(Liability.name)
        .all()
    )
    if not mortgages:
        return []
    mine = benchmark.compare(db, holdings, None, today=on, with_benchmark=False)
    if mine.yours is None or not mine.yearly or mine.since is None:
        return []
    yours = Decimal(str(round(mine.yours, 4)))
    return [
        MortgageAboveReturn(m, (m.interest_rate / 100).quantize(Decimal("0.00001")), yours, mine.since)
        for m in mortgages
        if m.interest_rate / 100 > yours
    ]


@dataclass
class BehindBenchmark:
    benchmark: benchmark.Benchmark
    yours: Decimal  # your investments' yearly return, 0.041 for 4.1%
    theirs: Decimal  # the benchmark's, on the same money paid in on the same days
    since: date

    @property
    def gap(self) -> Decimal:
        return self.theirs - self.yours


def behind_benchmark(db: Session, holdings: Holdings, on: date) -> BehindBenchmark | None:
    """Your investments, when their yearly return is more than 2 points behind the chosen
    benchmark's (Performance vs index). Only with a year or more of history, and the benchmark's
    prices at hand."""
    settings = db.query(InsightsSettings).filter(InsightsSettings.user_id == holdings.user_id).first()
    result = benchmark.compare(db, holdings, settings, today=on)
    if not result.yearly or result.yours is None or result.theirs is None or result.since is None:
        return None
    behind = BehindBenchmark(result.benchmark, Decimal(str(round(result.yours, 4))), Decimal(str(round(result.theirs, 4))),
                             result.since)
    return behind if behind.gap > BENCHMARK_GAP else None
