from sqlalchemy.orm import Session

from app.api.crud_router import make_crud_router
from app.modules.wealth.models.account import Account
from app.modules.wealth.models.valuation import Valuation
from app.modules.wealth.schemas.valuation import (
    ValuationCreate,
    ValuationRead,
    ValuationUpdate,
)
from app.modules.wealth.services.accounts import require_owned_account
from app.platform.events import VALUATION_RECORDED, publish


def _publish_recorded(db: Session, item: Valuation, _action: str) -> None:
    # Deletes too: removing a manual value can move what other apps derive from it.
    publish(db, VALUATION_RECORDED, user_id=item.user_id, account_id=item.account_id)

router = make_crud_router(
    prefix="/valuations",
    tag="valuations",
    model=Valuation,
    create_schema=ValuationCreate,
    update_schema=ValuationUpdate,
    read_schema=ValuationRead,
    entity_name="Valuation",
    order_by=Valuation.date,
    filter_column=Valuation.account_id,
    validate_write=require_owned_account,
    after_write=_publish_recorded,
    shared_via=(Account, Valuation.account_id),
)
