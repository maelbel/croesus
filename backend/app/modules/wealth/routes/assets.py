from fastapi import Depends
from sqlalchemy.orm import Session

from app.api.crud_router import make_crud_router
from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.users import User
from app.modules.wealth.models.asset import Asset
from app.modules.wealth.schemas.asset import (
    AssetCreate,
    AssetRead,
    AssetUpdate,
    PriceRefreshResult,
)
from app.modules.wealth.services.accounts import require_owned_account
from app.modules.wealth.services.holdings_valuation import (
    sync_account_valuation_from_holdings,
)
from app.modules.wealth.services.operation_import.importer import forget_asset
from app.modules.wealth.services.pricing import refresh_all_asset_prices


def _sync_valuation(db: Session, item: Asset, action: str) -> None:
    if action == "delete":
        forget_asset(db, item.id)  # its operations stay, no longer matched to it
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
    validate_write=require_owned_account,
    after_write=_sync_valuation,
)


@router.post("/refresh-prices", response_model=PriceRefreshResult)
def refresh_prices(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Manual trigger alongside the automatic background refresh (see app/main.py). Only
    refreshes the current user's assets, so the result never lists another owner's symbols."""
    result = refresh_all_asset_prices(db, user_id=user.id)
    return PriceRefreshResult(
        updated=result.updated,
        failed=result.failed,
        skipped_no_symbol=result.skipped_no_symbol,
    )
