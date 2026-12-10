"""What a history file says happened on the account, whatever its format.

Each operation is checked and normalized here, so every format gives the same rows: the amount's
sign comes from the type (a buy, a fee, a tax or a withdrawal takes money out), quantities and
fees are positive, and values are rounded to what the ledger keeps (8 decimals for quantities
and prices, cents for amounts and fees).
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.modules.wealth.models.operation import OperationType

MAX_OPERATIONS = 20_000
_EIGHT = Decimal("0.00000001")
_CENT = Decimal("0.01")
_MAX_AMOUNT = Decimal("1e12")
_MAX_NAME = 255
_MAX_SYMBOL = 20
_MAX_LABEL = 255

OUTFLOWS = frozenset({OperationType.BUY, OperationType.FEE, OperationType.TAX, OperationType.WITHDRAWAL})
TRADES = frozenset({OperationType.BUY, OperationType.SELL})


@dataclass(frozen=True)
class ParsedOperation:
    date: date
    type: OperationType
    isin: str | None
    symbol: str | None
    name: str | None
    quantity: Decimal | None
    price: Decimal | None
    fees: Decimal
    amount: Decimal
    split_ratio: Decimal | None
    label: str | None
    fitid: str | None = None  # the broker's id, with a suffix when one record gives two operations


@dataclass(frozen=True)
class RejectedOperation:
    index: int  # line (CSV) or record (OFX) in the file, from 1
    reason: str


@dataclass
class OperationStatement:
    format: str  # "ofx1", "ofx2" or "csv"
    currency: str | None
    operations: list[ParsedOperation] = field(default_factory=list)
    rejected: list[RejectedOperation] = field(default_factory=list)
    ignored_count: int = 0
    # CSV only: each type label in the file, with how many rows have it.
    label_counts: dict[str, int] = field(default_factory=dict)


def _round(value: Decimal, places: Decimal) -> Decimal:
    return value.quantize(places, rounding=ROUND_HALF_UP)


def make_operation(
    *,
    day: date,
    type_: OperationType,
    amount: Decimal,
    isin: str | None = None,
    symbol: str | None = None,
    name: str | None = None,
    quantity: Decimal | None = None,
    price: Decimal | None = None,
    fees: Decimal | None = None,
    split_ratio: Decimal | None = None,
    label: str | None = None,
    fitid: str | None = None,
) -> ParsedOperation:
    """A checked, normalized operation. Raises ValueError, with the reason shown to the user, for
    one that can't be imported."""
    symbol = (symbol or "").strip().upper() or None
    if symbol is not None and len(symbol) > _MAX_SYMBOL:
        raise ValueError(f"symbol {symbol!r} is longer than {_MAX_SYMBOL} characters")
    name = (name or "").strip()[:_MAX_NAME] or None
    has_security = bool(isin or symbol or name)

    if type_ in TRADES:
        if not has_security:
            raise ValueError(f"a {type_.value} needs a security (name, ISIN or symbol)")
        if quantity is None or quantity == 0:
            raise ValueError(f"a {type_.value} needs a quantity")
    if type_ == OperationType.SPLIT:
        if not has_security:
            raise ValueError("a split needs a security (name, ISIN or symbol)")
        if split_ratio is None or split_ratio <= 0:
            raise ValueError("a split needs a ratio")
    if abs(amount) >= _MAX_AMOUNT:
        raise ValueError(f"amount {amount} is out of range")
    for value, what in ((quantity, "quantity"), (price, "price"), (fees, "fees")):
        if value is not None and abs(value) >= _MAX_AMOUNT:
            raise ValueError(f"{what} {value} is out of range")

    amount = _round(abs(amount), _CENT)
    if type_ in OUTFLOWS:
        amount = -amount
    if type_ == OperationType.SPLIT:
        amount = Decimal("0.00")
    return ParsedOperation(
        date=day,
        type=type_,
        isin=isin,
        symbol=symbol,
        name=name,
        quantity=_round(abs(quantity), _EIGHT) if quantity is not None else None,
        price=_round(abs(price), _EIGHT) if price is not None else None,
        fees=_round(abs(fees), _CENT) if fees is not None else Decimal("0.00"),
        amount=amount,
        split_ratio=_round(split_ratio, _EIGHT) if split_ratio is not None else None,
        label=(label or "").strip()[:_MAX_LABEL] or None,
        fitid=fitid,
    )
