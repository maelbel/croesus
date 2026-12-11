"""How a planned change to the holdings reads in a review: the positions import's, and the
holdings computed from the operations ledger."""

from app.modules.wealth.models import Asset
from app.modules.wealth.schemas.position_import import HoldingChange, MissingHolding
from app.modules.wealth.services.position_import.importer import PlannedHolding


def holding_change(holding: PlannedHolding) -> HoldingChange:
    return HoldingChange(
        status=holding.status,
        asset_id=holding.asset.id if holding.asset is not None else None,
        matched_by=holding.matched_by,
        name=holding.asset.name if holding.asset is not None else holding.position.name,
        isin=holding.isin,
        symbol=holding.symbol,
        asset_class=holding.asset_class,
        quantity=holding.quantity,
        unit_cost=holding.unit_cost,
        unit_cost_from_price=holding.unit_cost_from_price,
        price=holding.position.price,
        previous_quantity=holding.previous_quantity,
        previous_unit_cost=holding.previous_unit_cost,
        unpriced=holding.unpriced,
    )


def missing_holding(asset: Asset) -> MissingHolding:
    return MissingHolding(asset_id=asset.id, name=asset.name, isin=asset.isin, symbol=asset.symbol, quantity=asset.quantity)
