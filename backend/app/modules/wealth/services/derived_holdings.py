"""An account's holdings computed from its operations ledger (#188, rule 4), opt-in per account.

The ledger is replayed (see operation_ledger.replay) into what is held of each security and its
PRU, and compared with the holdings the way a positions file is (#187): each security matched by
the holding its operations already point to, else by ISIN, then symbol, then exact name. A
security the ledger holds none of isn't a holding; a holding the ledger doesn't hold is missing,
and goes when the plan is applied, since the ledger is then what the holdings are.

Turning it on first shows that plan; applying it turns the mode on. While it's on, every
operations import or undo applies it again, and the holdings can't be edited by hand (quantity
and unit cost) or by a positions import. Turning it off keeps the holdings as they are.

A holding's price is the last trade's only until prices are fetched, as for a positions file.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.modules.wealth.models import Account, Asset, InvestmentOperation
from app.modules.wealth.services.holding_matcher import HoldingMatcher
from app.modules.wealth.services.holdings_valuation import (
    sync_account_valuation_from_holdings,
)
from app.modules.wealth.services.operation_import.importer import forget_asset
from app.modules.wealth.services.operation_ledger import (
    LedgerPosition,
    replay,
    security_key,
)
from app.modules.wealth.services.position_import.importer import (
    PlannedHolding,
    apply_holdings,
    planned_holding,
)
from app.modules.wealth.services.position_import.statement import ParsedPosition

_QUANTITY_PLACES = Decimal("0.00000001")  # as the holdings table keeps them
_COST_PLACES = Decimal("0.0001")
_PRICE_PLACES = Decimal("0.00000001")

LOCKED_MESSAGE = "This account's holdings are computed from its operations: turn that off to change them by hand."


@dataclass
class DerivedPlan:
    holdings: list[PlannedHolding] = field(default_factory=list)
    missing: list[Asset] = field(default_factory=list)
    incomplete: list[str] = field(default_factory=list)  # securities sold beyond what the ledger saw bought
    _operations: dict[int, list[InvestmentOperation]] = field(default_factory=dict)  # by id(holding)

    def count(self, status: str) -> int:
        return sum(holding.status == status for holding in self.holdings)


def _round(value: Decimal, places: Decimal) -> Decimal:
    return value.quantize(places, rounding=ROUND_HALF_UP)


def _parsed(position: LedgerPosition) -> ParsedPosition:
    price = _round(position.last_price, _PRICE_PLACES) if position.last_price is not None else None
    return ParsedPosition(
        name=position.name or position.isin or position.symbol or "?",
        isin=position.isin,
        symbol=position.symbol,
        quantity=_round(position.held, _QUANTITY_PLACES),
        unit_cost=_round(position.pru, _COST_PLACES),
        price=price,
    )


def _key_of(assets: list[Asset]) -> Callable[[InvestmentOperation], tuple | None]:
    """Which security an operation concerns, an operation saved before its holding existed being
    matched to it now (in memory: the plan writes nothing)."""
    by_id = {asset.id for asset in assets}
    matcher = HoldingMatcher(assets, once=False)

    def key_of(operation: InvestmentOperation) -> tuple | None:
        if operation.asset_id is None or operation.asset_id not in by_id:
            asset, _ = matcher.match(operation.isin, operation.symbol, operation.name)
            if asset is not None:
                return ("asset", asset.id)
        return security_key(operation)

    return key_of


def plan_derived_holdings(db: Session, account: Account) -> DerivedPlan:
    """What the ledger says the holdings are, against the current ones; writes nothing."""
    operations = db.query(InvestmentOperation).filter(InvestmentOperation.account_id == account.id).all()
    assets = db.query(Asset).filter(Asset.account_id == account.id).order_by(Asset.id).all()
    by_id = {asset.id: asset for asset in assets}
    positions = replay(operations, _key_of(assets)).positions

    plan = DerivedPlan()
    held: list[tuple[tuple, LedgerPosition, ParsedPosition]] = []
    for key, position in positions.items():
        if position.incomplete:
            plan.incomplete.append(position.name or position.isin or position.symbol or "?")
        parsed = _parsed(position)
        if parsed.quantity > 0:  # a security sold out isn't a holding
            held.append((key, position, parsed))
    plan.incomplete.sort()

    matcher = HoldingMatcher(assets, once=True)
    # Securities whose operations point to a holding take it first.
    matcher.taken |= {key[1] for key, _, _ in held if key[0] == "asset"}
    for key, position, parsed in held:
        if key[0] == "asset":
            asset, matched_by = by_id[key[1]], None
        else:
            asset, matched_by = matcher.match(parsed.isin, parsed.symbol, parsed.name)
        holding = planned_holding(account, parsed, asset, matched_by)
        plan.holdings.append(holding)
        plan._operations[id(holding)] = position.operations
    plan.missing = matcher.unmatched()
    return plan


def apply_derived_holdings(db: Session, account: Account, plan: DerivedPlan) -> list[Asset]:
    """Make the holdings what `plan` says, point each security's operations to its holding, and
    update the account's valuation. Returns the holdings added."""
    for asset in plan.missing:
        forget_asset(db, asset.id)
    added = apply_holdings(db, account, plan.holdings, plan.missing)
    new_assets = iter(added)  # in the order of the plan's added holdings
    for holding in plan.holdings:
        asset = holding.asset if holding.asset is not None else next(new_assets)
        for operation in plan._operations[id(holding)]:
            operation.asset_id = asset.id
    db.flush()
    sync_account_valuation_from_holdings(db, account.id)
    return added


def recompute_if_derived(db: Session, account: Account) -> None:
    """After the ledger changed: recompute the holdings of an account in derived mode."""
    if account.holdings_from_operations:
        apply_derived_holdings(db, account, plan_derived_holdings(db, account))


def require_manual_holdings(account: Account) -> None:
    if account.holdings_from_operations:
        raise HTTPException(status_code=409, detail=LOCKED_MESSAGE)
