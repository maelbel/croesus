from sqlalchemy.orm import Session

from app.api.crud_router import make_crud_router
from app.modules.wealth.models.account import Account
from app.modules.wealth.models.liability import Liability
from app.modules.wealth.schemas.account import AccountCreate, AccountRead, AccountUpdate
from app.platform.events import ACCOUNT_DELETED, publish


def _publish_deleted(db: Session, item: Account, action: str) -> None:
    if action == "delete":
        # Explicit: SQLite doesn't enforce the foreign key's ON DELETE SET NULL.
        db.query(Liability).filter(Liability.linked_account_id == item.id).update(
            {Liability.linked_account_id: None}, synchronize_session=False
        )
        publish(db, ACCOUNT_DELETED, user_id=item.user_id, account_id=item.id)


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
    after_write=_publish_deleted,
    shared_via=(Account, None),
)
