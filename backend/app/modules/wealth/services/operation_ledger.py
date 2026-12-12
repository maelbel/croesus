"""What an investment account's operations ledger says beyond its holdings (#188, rules 2 and 3):
realized gains, and its income and costs. The same replay gives what is held of each security,
from which holdings can be computed (rule 4, see derived_holdings.py).

PRU (prix de revient unitaire) is replayed per security in date order, as the French rule has it:
- a buy: PRU = (PRU × held + cost) / (held + quantity), the cost being what it took out of the
  account (price × quantity + fees);
- a sale leaves the PRU as it is, and realizes what it brought in (price × quantity − fees) less
  PRU × quantity;
- a split multiplies the quantity held and divides the PRU by its ratio.
A sale of more than the ledger saw bought (it starts after the first buys) can't be priced: it's
left out of realized gains and counted as such.

Amounts are taken from each operation's own `amount` (its cash effect, fees included), so a broker
that rounds its totals is followed exactly.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.wealth.models import InvestmentOperation, OperationType

CENT = Decimal("0.01")
_EPSILON = Decimal("0.00000001")
_TRADES = (OperationType.BUY, OperationType.SELL)


def security_key(operation: InvestmentOperation) -> tuple[str, object] | None:
    """Which security an operation concerns: the holding it matched, else what the file named."""
    if operation.asset_id is not None:
        return ("asset", operation.asset_id)
    for kind, value in (("isin", operation.isin), ("symbol", operation.symbol), ("name", operation.name)):
        if value:
            return (kind, value)
    return None


@dataclass
class LedgerPosition:
    """What the ledger says is held of one security after replaying it: the quantity, its PRU, how
    the file names the security (the latest name, ISIN and symbol seen), the last trade price, and
    its operations."""

    held: Decimal = Decimal(0)
    pru: Decimal = Decimal(0)
    name: str | None = None
    isin: str | None = None
    symbol: str | None = None
    last_price: Decimal | None = None
    incomplete: bool = False  # a sale of more than the ledger saw bought: it starts mid-way
    operations: list[InvestmentOperation] = field(default_factory=list)

    def note(self, operation: InvestmentOperation) -> None:
        self.operations.append(operation)
        self.name = operation.name or self.name
        self.isin = operation.isin or self.isin
        self.symbol = operation.symbol or self.symbol
        if operation.type in _TRADES and operation.quantity:
            self.last_price = operation.price or abs(operation.amount) / operation.quantity


@dataclass
class Replay:
    gains: dict[int, Decimal | None] = field(default_factory=dict)  # by sale id; None when unpriced
    positions: dict[tuple, LedgerPosition] = field(default_factory=dict)  # by security_key()


def replay(
    operations: list[InvestmentOperation], key_of: Callable[[InvestmentOperation], tuple | None] = security_key
) -> Replay:
    """Replay one account's operations, in any order, in date order, each security being what
    `key_of` says."""
    result = Replay()
    for operation in sorted(operations, key=lambda o: (o.date, o.id)):
        key = key_of(operation)
        if key is None:
            continue
        position = result.positions.setdefault(key, LedgerPosition())
        position.note(operation)
        if operation.type == OperationType.BUY and operation.quantity:
            cost = abs(operation.amount)
            held = position.held + operation.quantity
            position.pru = (position.pru * position.held + cost) / held
            position.held = held
        elif operation.type == OperationType.SELL and operation.quantity:
            if operation.quantity > position.held + _EPSILON:
                result.gains[operation.id] = None  # more sold than the ledger saw bought
                position.held, position.pru, position.incomplete = Decimal(0), Decimal(0), True
                continue
            result.gains[operation.id] = (operation.amount - position.pru * operation.quantity).quantize(CENT)
            position.held -= operation.quantity
            if position.held <= _EPSILON:
                position.held, position.pru = Decimal(0), Decimal(0)
        elif operation.type == OperationType.SPLIT and operation.split_ratio:
            position.held *= operation.split_ratio
            position.pru /= operation.split_ratio
            if position.last_price is not None:
                position.last_price /= operation.split_ratio
    return result


def realized_gains(operations: list[InvestmentOperation]) -> dict[int, Decimal | None]:
    """Each sale's realized gain, by operation id; None for a sale that can't be priced.
    `operations` are one account's, in any order."""
    return replay(operations).gains


@dataclass
class Period:
    """Income and costs over a period. Costs are positive amounts."""

    dividends: Decimal = Decimal(0)
    interest: Decimal = Decimal(0)
    fees: Decimal = Decimal(0)  # fee operations plus the fees of buys and sales
    taxes: Decimal = Decimal(0)
    realized_gains: Decimal = Decimal(0)
    unpriced_sales: int = 0

    def add(self, operation: InvestmentOperation, gain: Decimal | None) -> None:
        if operation.type == OperationType.DIVIDEND:
            self.dividends += operation.amount
        elif operation.type == OperationType.INTEREST:
            self.interest += operation.amount
        elif operation.type == OperationType.FEE:
            self.fees += -operation.amount
        elif operation.type == OperationType.TAX:
            self.taxes += -operation.amount
        if operation.type in _TRADES:
            self.fees += operation.fees
        if operation.type == OperationType.SELL:
            if gain is None:
                self.unpriced_sales += 1
            else:
                self.realized_gains += gain

    def rounded(self) -> "Period":
        return Period(
            dividends=self.dividends.quantize(CENT),
            interest=self.interest.quantize(CENT),
            fees=self.fees.quantize(CENT),
            taxes=self.taxes.quantize(CENT),
            realized_gains=self.realized_gains.quantize(CENT),
            unpriced_sales=self.unpriced_sales,
        )


@dataclass
class IncomeCosts:
    first_operation: date | None
    last_12_months: Period = field(default_factory=Period)
    since_start: Period = field(default_factory=Period)


def one_year_before(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year - 1, day=28)


def income_costs(db: Session, account_id: int, today: date) -> IncomeCosts:
    """The account's income and costs over the last 12 months (after the same day a year ago, up to
    today) and since its first operation."""
    operations = db.query(InvestmentOperation).filter(InvestmentOperation.account_id == account_id).all()
    if not operations:
        return IncomeCosts(first_operation=None, last_12_months=Period().rounded(), since_start=Period().rounded())
    gains = realized_gains(operations)
    year_ago = one_year_before(today)
    result = IncomeCosts(first_operation=min(o.date for o in operations))
    for operation in operations:
        gain = gains.get(operation.id)
        result.since_start.add(operation, gain)
        if year_ago < operation.date <= today:
            result.last_12_months.add(operation, gain)
    result.since_start = result.since_start.rounded()
    result.last_12_months = result.last_12_months.rounded()
    return result


def accounts_with_operations(db: Session, account_ids: Iterable[int]) -> list[int]:
    """Those of `account_ids` that have at least one operation."""
    return [account_id for (account_id,) in db.query(InvestmentOperation.account_id).filter(
        InvestmentOperation.account_id.in_(tuple(account_ids))
    ).distinct()]

