from fastapi import Depends
from sqlalchemy.orm import Session

from app.api.crud_router import make_crud_router
from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.users import User
from app.modules.wealth.models.account import Account
from app.modules.wealth.models.asset import Asset
from app.modules.wealth.schemas.asset import (
    AssetCreate,
    AssetRead,
    AssetUpdate,
    PriceRefreshResult,
)
from app.modules.wealth.services.accounts import require_owned_account
from app.modules.wealth.services.derived_holdings import require_manual_holdings
from app.modules.wealth.services.holdings_valuation import (
    sync_account_valuation_from_holdings,
)
from app.modules.wealth.services.operation_import.importer import forget_asset
from app.modules.wealth.services.pricing import refresh_all_asset_prices


def _sync_valuation(db: Session, item: Asset, action: str) -> None:
    if action == "delete":
        forget_asset(db, item.id)  # its operations stay, no longer matched to it
    sync_account_valuation_from_holdings(db, item.account_id)


_DERIVED_FIELDS = ("quantity", "unit_cost")  # what the ledger sets while holdings are derived


def _check_account(db: Session, fields: dict, user: User) -> None:
    require_owned_account(db, fields, user)
    if "account_id" in fields:  # a new holding
        require_manual_holdings(db.get(Account, fields["account_id"]))


def _check_change(db: Session, item: Asset, fields: dict, action: str) -> None:
    """A derived holding keeps its name, symbol, ISIN and class editable, so prices can be
    fetched; its quantity and unit cost, and whether it exists, come from the ledger."""
    if action == "delete" or any(name in fields and fields[name] != getattr(item, name) for name in _DERIVED_FIELDS):
        require_manual_holdings(item.account)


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
    validate_write=_check_account,
    check_change=_check_change,
    after_write=_sync_valuation,
    shared_via=(Account, Asset.account_id),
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
