from app.api.crud_router import make_crud_router
from app.modules.wealth.models.account import Account
from app.modules.wealth.schemas.account import AccountCreate, AccountRead, AccountUpdate

router = make_crud_router(
    prefix="/accounts",
    tag="accounts",
    model=Account,
    create_schema=AccountCreate,
    update_schema=AccountUpdate,
    read_schema=AccountRead,
    entity_name="Account",
    order_by=Account.name,
    include_get_by_id=True,
)
