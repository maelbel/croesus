from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.household import SCOPE_DESCRIPTION, Scope
from app.core.users import User
from app.modules.wealth.models.currency import Currency
from app.modules.wealth.services.holdings import holdings_for
from app.modules.wealth.services.networth import (
    get_current_net_worth,
    get_net_worth_history,
)

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/net-worth")
def current_net_worth(
    currency: Currency | None = Query(None),
    scope: Scope = Query(Scope.MINE, description=SCOPE_DESCRIPTION),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return get_current_net_worth(db, holdings_for(db, user.id, scope), currency)


@router.get("/net-worth/history")
def net_worth_history(
    currency: Currency | None = Query(None),
    scope: Scope = Query(Scope.MINE, description=SCOPE_DESCRIPTION),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return get_net_worth_history(db, holdings_for(db, user.id, scope), currency)
