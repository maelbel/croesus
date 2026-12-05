from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.crud_router import make_crud_router
from app.core.database import get_db
from app.modules.wealth.models.account import Account
from app.modules.wealth.models.asset import Asset
from app.modules.wealth.schemas.asset import (
    AssetCreate,
    AssetRead,
    AssetUpdate,
    PriceRefreshResult,
)
from app.modules.wealth.services.holdings_valuation import (
    sync_account_valuation_from_holdings,
)
from app.modules.wealth.services.pricing import refresh_all_asset_prices


def _require_account(db: Session, payload: AssetCreate) -> None:
    if db.get(Account, payload.account_id) is None:
        raise HTTPException(status_code=404, detail="Account not found")


def _sync_valuation(db: Session, item: Asset, _action: str) -> None:
    sync_account_valuation_from_holdings(db, item.account_id)


router = make_crud_router(
    prefix="/assets",
    tag="assets",
    model=Asset,
    create_schema=AssetCreate,
    update_schema=AssetUpdate,
    read_schema=AssetRead,
    entity_name="Asset",
    order_by=Asset.name,
    filter_column=Asset.account_id,
    validate_create=_require_account,
    after_write=_sync_valuation,
)


@router.post("/refresh-prices", response_model=PriceRefreshResult)
def refresh_prices(db: Session = Depends(get_db)):
    """Manual trigger alongside the automatic background refresh (see app/main.py)."""
    result = refresh_all_asset_prices(db)
    return PriceRefreshResult(
        updated=result.updated,
        failed=result.failed,
        skipped_no_symbol=result.skipped_no_symbol,
    )
