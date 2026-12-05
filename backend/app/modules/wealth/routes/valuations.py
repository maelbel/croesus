from app.api.crud_router import make_crud_router
from app.modules.wealth.models.valuation import Valuation
from app.modules.wealth.schemas.valuation import (
    ValuationCreate,
    ValuationRead,
    ValuationUpdate,
)
from app.modules.wealth.services.accounts import require_owned_account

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
)
