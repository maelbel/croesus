"""Performance vs index: your investments' yearly return (XIRR) next to the same money, paid in on
the same days, in an index — or at an expected yearly return.

The flows are the contributions linked to investment accounts (the same accounts as the
"Contributions vs performance" totals), plus, for an account already worth something before its
first linked contribution, that first valuation; today's value is their latest valuations.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.cashflow.models import Transaction
from app.modules.cashflow.services.allocations import CONTRIBUTION
from app.modules.insights.models import BenchmarkKind, InsightsSettings
from app.modules.insights.service import INVESTMENT_TYPES
from app.modules.wealth.models import Account, Valuation
from app.modules.wealth.services import fx
from app.modules.wealth.services.price_history import (
    Closes,
    PriceHistoryUnavailableError,
    UnknownSymbolError,
    closes_in,
)
from app.platform.links import Link

# The indexes on offer, by key: (Yahoo symbol, name). MSCI World through the iShares fund listed in
# Amsterdam, in euros: Yahoo has no free series for the index itself.
INDEXES = {
    "cac40": ("^FCHI", "CAC 40"),
    "sp500": ("^GSPC", "S&P 500"),
    "msci_world": ("IWDA.AS", "MSCI World"),
}
DEFAULT_INDEX = "msci_world"
YEAR_DAYS = 365
CENT = Decimal("0.01")


def xirr(flows: list[tuple[date, float]]) -> float | None:
    """The yearly rate that brings the flows (money paid in negative, money out positive) to zero
    at the first one's date. None when it has no answer (flows all one sign, or under one day)."""
    if len(flows) < 2 or all(amount >= 0 for _, amount in flows) or all(amount <= 0 for _, amount in flows):
        return None
    start = min(day for day, _ in flows)
    years = [((day - start).days / YEAR_DAYS, amount) for day, amount in flows]
    if max(t for t, _ in years) <= 0:
        return None

    def value(rate: float) -> float:
        return sum(amount / (1 + rate) ** t for t, amount in years)

    def slope(rate: float) -> float:
        return sum(-t * amount / (1 + rate) ** (t + 1) for t, amount in years)

    rate = 0.1
    for _ in range(50):
        d = slope(rate)
        if d == 0:
            break
        step = value(rate) / d
        rate -= step
        if rate <= -0.9999:
            break
        if abs(step) < 1e-10:
            return rate
    # Newton wandered off: bisect between a total loss and +10,000% a year.
    low, high = -0.9999, 100.0
    if value(low) * value(high) > 0:
        return None
    for _ in range(200):
        middle = (low + high) / 2
        if value(low) * value(middle) <= 0:
            high = middle
        else:
            low = middle
    return (low + high) / 2


def growth(paid: Decimal, value: Decimal, flows: list[tuple[date, float]], today: date, since: date) -> tuple[float | None, bool]:
    """The yearly rate (money-weighted), or under a year of history the total return, and which it is."""
    if (today - since).days < YEAR_DAYS:
        return (float(value / paid) - 1 if paid else None), False
    return xirr([*flows, (today, float(value))]), True


@dataclass
class Benchmark:
    kind: BenchmarkKind
    key: str | None  # the index key, for an index
    symbol: str | None
    rate: Decimal | None
    label: str


def benchmark_of(settings: InsightsSettings | None) -> Benchmark:
    if settings is None or settings.benchmark_kind == BenchmarkKind.INDEX:
        key = settings.benchmark_symbol if settings and settings.benchmark_symbol in INDEXES else DEFAULT_INDEX
        symbol, name = INDEXES[key]
        return Benchmark(BenchmarkKind.INDEX, key, symbol, None, name)
    if settings.benchmark_kind == BenchmarkKind.SYMBOL:
        return Benchmark(BenchmarkKind.SYMBOL, None, settings.benchmark_symbol, None, settings.benchmark_symbol or "")
    return Benchmark(BenchmarkKind.RATE, None, None, settings.benchmark_rate, "")


@dataclass
class Point:
    day: date
    value: Decimal
    paid_in: Decimal
    benchmark: Decimal | None


@dataclass
class Comparison:
    benchmark: Benchmark
    currency: str
    accounts: list[Account]  # those that can be compared: investment accounts with contributions
    since: date | None = None
    yearly: bool = False
    yours: float | None = None
    theirs: float | None = None
    value: Decimal = Decimal(0)
    paid_in: Decimal = Decimal(0)
    opening: Decimal = Decimal(0)  # in paid_in: what the accounts were worth before their first contribution
    benchmark_value: Decimal | None = None
    available: bool = True  # False when the index's prices couldn't be fetched
    points: list[Point] = field(default_factory=list)


def _contributions(db: Session, user_id: int, account_ids: list[int]) -> list[tuple[int, date, Decimal]]:
    """Each contribution linked to these accounts: (account, day, amount paid in)."""
    if not account_ids:
        return []
    rows = (
        db.query(Link.target_id, Transaction.date, Transaction.amount)
        .join(Transaction, Transaction.id == Link.source_id)
        .filter(Link.user_id == user_id, Link.kind == CONTRIBUTION, Link.source_type == "transaction",
                Link.target_type == "account", Link.target_id.in_(account_ids))
        .order_by(Transaction.date)
        .all()
    )
    return [(account_id, day, -amount) for account_id, day, amount in rows]


def _month_ends(start: date, today: date) -> list[date]:
    """The last day of each month from `start`'s to the one before today's, then today."""
    days = []
    year, month = start.year, start.month
    while (year, month) < (today.year, today.month):
        following = date(year + (month == 12), month % 12 + 1, 1)
        days.append(following - timedelta(days=1))
        year, month = following.year, following.month
    return [*days, today]


def _value_on(history: list[tuple[date, Decimal]], day: date) -> Decimal | None:
    value = None
    for valued_on, amount in history:
        if valued_on > day:
            break
        value = amount
    return value


def compare(db: Session, user_id: int, settings: InsightsSettings | None, account_id: int | None = None,
            today: date | None = None, with_benchmark: bool = True) -> Comparison:
    """Your accounts against the chosen benchmark; with_benchmark=False works out your side only,
    without asking for any index prices."""
    today = today or datetime.now(UTC).date()
    currency = get_settings().reference_currency
    benchmark = benchmark_of(settings)
    investment_accounts = (
        db.query(Account).filter(Account.user_id == user_id, Account.type.in_(INVESTMENT_TYPES)).order_by(Account.name).all()
    )
    flows_by_account: dict[int, list[tuple[date, Decimal]]] = {}
    history: dict[int, list[tuple[date, Decimal]]] = {}
    opening: dict[int, Decimal] = {}
    for account in investment_accounts:
        contributions = _contributions(db, user_id, [account.id])
        valuations = (
            db.query(Valuation.date, Valuation.value).filter(Valuation.account_id == account.id).order_by(Valuation.date).all()
        )
        if not contributions or not valuations:
            continue
        try:
            rate = fx.get_rate(db, account.currency, currency)
        except fx.FxRateUnavailableError:
            continue
        flows = [(day, amount * rate) for _, day, amount in contributions]
        # Money already in the account when its history starts: its first valuation, when that comes
        # before its first linked contribution, counts as paid in on that day.
        first_valued_on, first_value = valuations[0]
        if first_valued_on < flows[0][0]:
            flows.insert(0, (first_valued_on, first_value * rate))
            opening[account.id] = first_value * rate
        flows_by_account[account.id] = flows
        history[account.id] = [(day, value * rate) for day, value in valuations]
    comparable = [a for a in investment_accounts if a.id in flows_by_account]
    result = Comparison(benchmark, currency, comparable)

    chosen = [account_id] if account_id in flows_by_account else list(flows_by_account)
    if account_id is not None and account_id not in flows_by_account:
        chosen = []
    flows = sorted((day, amount) for a in chosen for day, amount in flows_by_account[a])
    if not flows:
        return result
    since = flows[0][0]
    result.since = since
    result.opening = sum((opening.get(a, Decimal(0)) for a in chosen), Decimal(0)).quantize(CENT)

    closes: Closes | None = None
    if with_benchmark and benchmark.kind != BenchmarkKind.RATE and benchmark.symbol:
        try:
            closes = closes_in(db, benchmark.symbol, since, currency, today)
        except (PriceHistoryUnavailableError, UnknownSymbolError):
            closes = None
        if closes is None or closes.on(today) is None:
            result.available = False
            closes = None

    def account_value(a: int, day: date) -> Decimal:
        # Before its first valuation, an account is taken to be worth what was paid into it.
        valued = _value_on(history[a], day)
        if valued is not None:
            return valued
        return sum((amount for paid_on, amount in flows_by_account[a] if paid_on <= day), Decimal(0))

    def benchmark_on(day: date) -> Decimal | None:
        if not with_benchmark:
            return None
        if benchmark.kind == BenchmarkKind.RATE:
            rate = float(benchmark.rate or 0)
            return sum(
                (amount * Decimal(str((1 + rate) ** ((day - paid_on).days / YEAR_DAYS))) for paid_on, amount in flows if paid_on <= day),
                Decimal(0),
            )
        if closes is None:
            return None
        price_now = closes.on(day)
        units = Decimal(0)
        for paid_on, amount in flows:
            if paid_on > day:
                break
            price = closes.on(paid_on) or (closes.closes[0] if closes.closes else None)
            if price:
                units += amount / price
        return units * price_now if price_now else None

    for day in _month_ends(since, today):
        paid = sum((amount for paid_on, amount in flows if paid_on <= day), Decimal(0))
        value = sum((account_value(a, day) for a in chosen), Decimal(0))
        theirs = benchmark_on(day)
        result.points.append(Point(day, value.quantize(CENT), paid.quantize(CENT), theirs.quantize(CENT) if theirs is not None else None))

    last = result.points[-1]
    result.value, result.paid_in, result.benchmark_value = last.value, last.paid_in, last.benchmark
    float_flows = [(day, -float(amount)) for day, amount in flows]
    result.yours, result.yearly = growth(last.paid_in, last.value, float_flows, today, since)
    if last.benchmark is not None:
        result.theirs, _ = growth(last.paid_in, last.benchmark, float_flows, today, since)
    return result
