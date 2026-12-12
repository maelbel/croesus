from collections.abc import Callable
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.users import User
from app.modules.budget.schemas.left_to_spend import (
    BudgetLineRead,
    BudgetMonthLineRead,
    BudgetMonthRead,
    BudgetMonthUpdate,
    BudgetSettingsRead,
    BudgetSettingsUpdate,
    LeftToSpendRead,
    ScheduledPaymentRead,
)
from app.modules.budget.services.budget_month import (
    BudgetMonth,
    budget_month,
    copy_previous_plan,
    plan_from_last_spending,
    plan_lines,
    rest_to_everything_else,
)
from app.modules.budget.services.left_to_spend import left_to_spend
from app.modules.budget.services.month_plan import (
    first_of_month,
    planned_amounts,
    set_planned,
)
from app.modules.cashflow.services.month_schedule import ScheduledPayment
from app.modules.cashflow.services.recurring import today

router = APIRouter(prefix="/budget", tags=["budget"])


@router.get("/settings", response_model=BudgetSettingsRead)
def get_budget_settings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    month = first_of_month(today())
    return BudgetSettingsRead(everything_else_monthly=planned_amounts(db, user.id, month).everything_else)


@router.put("/settings", response_model=BudgetSettingsRead)
def update_budget_settings(
    payload: BudgetSettingsUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """The "everything else" amount is this month's plan for it."""
    month = first_of_month(today())
    set_planned(db, user.id, month, None, payload.everything_else_monthly, current_month=month)
    db.commit()
    return BudgetSettingsRead(everything_else_monthly=payload.everything_else_monthly)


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


# --- A month's budget --------------------------------------------------------------------------

MonthPath = Path(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM", examples=["2026-12"])


def _month(value: str) -> date:
    year, month = value.split("-")
    try:
        return date(int(year), int(month), 1)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="Not a month.") from error


def _payment(payment: ScheduledPayment) -> ScheduledPaymentRead:
    return ScheduledPaymentRead(
        recurring_id=payment.recurring_id,
        payee_name=payment.payee_name,
        due=payment.due,
        amount=payment.amount,
        done=payment.done,
        paid_on=payment.paid_on,
    )


def _read(plan: BudgetMonth) -> BudgetMonthRead:
    return BudgetMonthRead(
        month=plan.month,
        today=plan.today,
        currency=plan.currency,
        timing=plan.timing,
        editable=plan.editable,
        expected_income=plan.expected_income,
        fixed_bills=plan.fixed_bills,
        planned_savings=plan.planned_savings,
        free=plan.free,
        planned_total=plan.planned_total,
        not_planned=plan.not_planned,
        spent=plan.spent,
        days_left=plan.days_left,
        month_elapsed=plan.month_elapsed,
        lines=[
            BudgetMonthLineRead(
                envelope_id=line.envelope_id,
                name=line.name,
                planned=line.planned,
                spent=line.spent,
                left=line.left,
                left_per_day=plan.left_per_day(line),
            )
            for line in plan.lines
        ],
        income=[_payment(p) for p in plan.income],
        bills=[_payment(p) for p in plan.bills],
        savings=[_payment(p) for p in plan.savings],
    )


def _change(db: Session, user: User, month: str, action: Callable[[BudgetMonth], None]) -> BudgetMonthRead:
    first = _month(month)
    action(budget_month(db, user.id, first, today()))
    db.commit()
    return _read(budget_month(db, user.id, first, today()))


@router.get("/months/{month}", response_model=BudgetMonthRead)
def get_budget_month(month: str = MonthPath, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _read(budget_month(db, user.id, _month(month), today()))


@router.put("/months/{month}/lines", response_model=BudgetMonthRead)
def plan_budget_lines(
    payload: BudgetMonthUpdate,
    month: str = MonthPath,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Set planned amounts; lines left out keep theirs."""
    amounts = {line.envelope_id: line.planned for line in payload.lines}
    return _change(db, user, month, lambda plan: plan_lines(db, user, plan, amounts))


@router.post("/months/{month}/copy-previous", response_model=BudgetMonthRead)
def copy_previous_month(month: str = MonthPath, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Plan every line as last month did."""
    return _change(db, user, month, lambda plan: copy_previous_plan(db, user, plan))


@router.post("/months/{month}/use-last-spending", response_model=BudgetMonthRead)
def use_last_spending(month: str = MonthPath, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Plan every line at what it spent last month."""
    return _change(db, user, month, lambda plan: plan_from_last_spending(db, user, plan))


@router.post("/months/{month}/rest-to-everything-else", response_model=BudgetMonthRead)
def put_rest_in_everything_else(
    month: str = MonthPath, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """Put what's not planned yet into "everything else"."""
    return _change(db, user, month, lambda plan: rest_to_everything_else(db, user, plan))
