"""What a positions file says the account holds, whatever its format.

Values are checked and rounded to what the holdings table keeps (8 decimals for quantities and
prices, 4 for unit costs), so comparing them with the holdings is exact: importing the same file
twice finds nothing to change.
"""

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from app.modules.wealth.models.asset import AssetClass

MAX_POSITIONS = 5_000
_QUANTITY_PLACES = Decimal("0.00000001")
_PRICE_PLACES = Decimal("0.00000001")
_COST_PLACES = Decimal("0.0001")
_MAX_UNIT_COST = Decimal("1e10")  # Numeric(14, 4)
_MAX_PRICE = Decimal("1e12")  # Numeric(20, 8)
_MAX_SYMBOL = 20
_MAX_NAME = 255

_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")


@dataclass(frozen=True)
class ParsedPosition:
    name: str
    isin: str | None
    symbol: str | None
    quantity: Decimal
    unit_cost: Decimal | None  # None when the file doesn't give it (OFX)
    price: Decimal | None
    asset_class: AssetClass | None = None  # None when the file doesn't say

    @property
    def cost_or_price(self) -> Decimal:
        """The unit cost, or the price when the file gives no cost (one of them is always set)."""
        return self.unit_cost if self.unit_cost is not None else self.price  # type: ignore[return-value]


@dataclass(frozen=True)
class RejectedPosition:
    index: int  # line (CSV) or position (OFX) in the file, from 1
    reason: str


@dataclass
class PositionStatement:
    format: str  # "ofx1", "ofx2" or "csv"
    currency: str | None
    positions: list[ParsedPosition] = field(default_factory=list)
    rejected: list[RejectedPosition] = field(default_factory=list)


def is_valid_isin(value: str) -> bool:
    """Two letters, nine letters or digits, and a check digit that matches (ISO 6166)."""
    if not _ISIN.fullmatch(value):
        return False
    digits = "".join(str(int(char, 36)) for char in value)
    total = 0
    for position, char in enumerate(reversed(digits)):
        digit = int(char)
        if position % 2:
            digit = digit * 2 - 9 if digit > 4 else digit * 2
        total += digit
    return total % 10 == 0


def normalize_isin(raw: str) -> str:
    value = re.sub(r"\s", "", raw).upper()
    if not is_valid_isin(value):
        raise ValueError(f"{raw.strip()!r} isn't a valid ISIN")
    return value


def make_position(
    *,
    name: str,
    isin: str | None,
    symbol: str | None,
    quantity: Decimal,
    unit_cost: Decimal | None,
    price: Decimal | None,
    asset_class: AssetClass | None = None,
) -> ParsedPosition | None:
    """A checked position, or None for a closed one (quantity 0), which the account doesn't hold.
    Raises ValueError, with the reason shown to the user, for one that can't be imported."""
    symbol = (symbol or "").strip().upper() or None
    if symbol is not None and len(symbol) > _MAX_SYMBOL:
        raise ValueError(f"symbol {symbol!r} is longer than {_MAX_SYMBOL} characters")
    name = (name or "").strip() or symbol or isin or ""
    if not name:
        raise ValueError("missing name")
    if quantity < 0:
        raise ValueError("negative quantity (short positions aren't supported)")
    quantity = quantity.quantize(_QUANTITY_PLACES, rounding=ROUND_HALF_UP)
    if quantity == 0:
        return None
    if unit_cost is not None:
        if not 0 <= unit_cost < _MAX_UNIT_COST:
            raise ValueError(f"unit cost {unit_cost} is out of range")
        unit_cost = unit_cost.quantize(_COST_PLACES, rounding=ROUND_HALF_UP)
    if price is not None:
        if not 0 <= price < _MAX_PRICE:
            raise ValueError(f"price {price} is out of range")
        price = price.quantize(_PRICE_PLACES, rounding=ROUND_HALF_UP)
    if unit_cost is None and price is None:
        raise ValueError("no unit cost or price")
    return ParsedPosition(
        name=name[:_MAX_NAME],
        isin=isin,
        symbol=symbol,
        quantity=quantity,
        unit_cost=unit_cost,
        price=price,
        asset_class=asset_class,
    )


def merge_duplicates(positions: list[ParsedPosition]) -> list[ParsedPosition]:
    """One position per security: a broker may list it once per sub-account (cash, margin...).
    Quantities add up and unit costs are averaged by quantity, so each holding is compared once."""
    merged: dict[tuple[str, str], ParsedPosition] = {}
    for position in positions:
        key = _identity(position)
        earlier = merged.get(key)
        merged[key] = position if earlier is None else _combine(earlier, position)
    return list(merged.values())


def _identity(position: ParsedPosition) -> tuple[str, str]:
    if position.isin:
        return ("isin", position.isin)
    if position.symbol:
        return ("symbol", position.symbol)
    return ("name", position.name)


def _combine(first: ParsedPosition, second: ParsedPosition) -> ParsedPosition:
    quantity = first.quantity + second.quantity
    unit_cost = None
    if first.unit_cost is not None and second.unit_cost is not None:
        total_cost = first.unit_cost * first.quantity + second.unit_cost * second.quantity
        unit_cost = (total_cost / quantity).quantize(_COST_PLACES, rounding=ROUND_HALF_UP)
    return ParsedPosition(
        name=first.name,
        isin=first.isin or second.isin,
        symbol=first.symbol or second.symbol,
        quantity=quantity,
        unit_cost=unit_cost,
        price=first.price if first.price is not None else second.price,
        asset_class=first.asset_class or second.asset_class,
    )
