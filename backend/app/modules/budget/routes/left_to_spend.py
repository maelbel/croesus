from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.users import User
from app.modules.budget.models import BudgetSettings
from app.modules.budget.schemas.left_to_spend import (
    BudgetLineRead,
    BudgetSettingsRead,
    BudgetSettingsUpdate,
    LeftToSpendRead,
)
from app.modules.budget.services.left_to_spend import (
    everything_else_budget,
    left_to_spend,
)
from app.modules.cashflow.services.recurring import today

router = APIRouter(prefix="/budget", tags=["budget"])


@router.get("/settings", response_model=BudgetSettingsRead)
def get_budget_settings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return BudgetSettingsRead(everything_else_monthly=everything_else_budget(db, user.id))


@router.put("/settings", response_model=BudgetSettingsRead)
def update_budget_settings(
    payload: BudgetSettingsUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    settings = db.query(BudgetSettings).filter(BudgetSettings.user_id == user.id).one_or_none()
    if settings is None:
        settings = BudgetSettings(user_id=user.id)
        db.add(settings)
    settings.everything_else_monthly = payload.everything_else_monthly
    db.commit()
    return BudgetSettingsRead(everything_else_monthly=settings.everything_else_monthly)


@router.get("/left-to-spend", response_model=LeftToSpendRead)
def get_left_to_spend(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    result = left_to_spend(db, user.id, today())
    return LeftToSpendRead(
        today=result.today,
        currency=result.currency,
        payday=result.cash.payday,
        payday_is_income=result.cash.payday_is_income,
        days_until_payday=result.days_until_payday,
        budget_total=result.budget_total,
        spent=result.spent,
        budget_left=result.budget_left,
        balance=result.cash.balance,
        bills_before_payday=result.cash.bills_before_payday,
        cash_left=result.cash_left,
        left=result.left,
        limited_by=result.limited_by,
        per_day=result.per_day,
        budget_used=result.budget_used,
        month_elapsed=result.month_elapsed,
        lines=[
            BudgetLineRead(envelope_id=line.envelope_id, name=line.name, budget=line.budget, spent=line.spent, left=line.left)
            for line in result.lines
        ],
    )
