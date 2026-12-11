from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.users import User
from app.modules.wealth.models import InvestmentOperation
from app.modules.wealth.routes.holding_review import holding_change, missing_holding
from app.modules.wealth.schemas.derived_holdings import (
    DerivedHoldingsApplied,
    DerivedHoldingsPreview,
)
from app.modules.wealth.services.accounts import require_broker_account
from app.modules.wealth.services.derived_holdings import (
    apply_derived_holdings,
    plan_derived_holdings,
)

router = APIRouter(prefix="/accounts/{account_id}/derived-holdings", tags=["operations"])


def _operation_count(db: Session, account_id: int) -> int:
    return db.query(InvestmentOperation).filter(InvestmentOperation.account_id == account_id).count()


@router.get("", response_model=DerivedHoldingsPreview)
def preview_derived_holdings(account_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The holdings the account's operations give, against its current ones. Saves nothing."""
    account = require_broker_account(db, user, account_id)
    plan = plan_derived_holdings(db, account)
    return DerivedHoldingsPreview(
        enabled=account.holdings_from_operations,
        operation_count=_operation_count(db, account_id),
        added_count=plan.count("added"),
        changed_count=plan.count("changed"),
        unchanged_count=plan.count("unchanged"),
        removed_count=len(plan.missing),
        holdings=[holding_change(holding) for holding in plan.holdings],
        missing=[missing_holding(asset) for asset in plan.missing],
        incomplete=plan.incomplete,
    )


@router.post("", response_model=DerivedHoldingsApplied)
def enable_derived_holdings(account_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Turn derived mode on: the holdings become what the preview shows (holdings the ledger
    doesn't hold are removed), and every later operations import or undo recomputes them."""
    account = require_broker_account(db, user, account_id)
    if account.holdings_from_operations:
        raise HTTPException(status_code=409, detail="This account's holdings are already computed from its operations.")
    if _operation_count(db, account_id) == 0:
        raise HTTPException(status_code=409, detail="Import the account's operations first.")
    plan = plan_derived_holdings(db, account)
    added = apply_derived_holdings(db, account, plan)
    account.holdings_from_operations = True
    db.commit()
    return DerivedHoldingsApplied(added_count=len(added), changed_count=plan.count("changed"), removed_count=len(plan.missing))


@router.delete("", status_code=204)
def disable_derived_holdings(account_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Turn derived mode off. The holdings stay as they are, and can be edited by hand again."""
    account = require_broker_account(db, user, account_id)
    account.holdings_from_operations = False
    db.commit()
