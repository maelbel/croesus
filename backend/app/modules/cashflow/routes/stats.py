from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.users import User
from app.modules.cashflow.schemas.stats import (
    CashflowSettingsRead,
    CashflowSettingsUpdate,
    CategorySpendingRead,
    CategoryTotalRead,
    CategoryTotals,
    MonthlyStats,
    MonthStatsRead,
    SpendingByCategory,
)
from app.modules.cashflow.services.recurring import today
from app.modules.cashflow.services.settings import (
    low_balance_buffer,
    set_low_balance_buffer,
)
from app.modules.cashflow.services.stats import (
    CENT,
    month_start,
    monthly_stats,
    net_by_category,
    spending_by_category,
)

router = APIRouter(prefix="/cashflow", tags=["cashflow"])


@router.get("/stats/monthly", response_model=MonthlyStats)
def get_monthly_stats(
    months: int = Query(7, ge=2, le=37, description="How many months, the current one included"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Income, spending and savings rate per month, oldest first."""
    stats = monthly_stats(db, user.id, today(), months)
    complete = [m for m in stats[:-1] if m.income or m.spending]
    return MonthlyStats(
        currency=get_settings().reference_currency,
        months=[
            MonthStatsRead(month=m.month, income=m.income, spending=m.spending, net=m.net, savings_rate=m.savings_rate)
            for m in stats
        ],
        average_income=(sum(m.income for m in complete) / len(complete)).quantize(CENT) if complete else None,
        average_spending=(sum(m.spending for m in complete) / len(complete)).quantize(CENT) if complete else None,
    )


@router.get("/stats/categories", response_model=SpendingByCategory)
def get_spending_by_category(
    month: date | None = Query(None, description="Any day of the month; the current month when left out"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """The month's spending per top-level category."""
    first = month_start(month or today())
    lines = spending_by_category(db, user.id, first)
    return SpendingByCategory(
        currency=get_settings().reference_currency,
        month=first,
        total=sum((line.amount for line in lines), Decimal(0)),
        categories=[CategorySpendingRead(category_id=line.category_id, amount=line.amount) for line in lines],
    )


@router.get("/stats/category-totals", response_model=CategoryTotals)
def get_category_totals(
    month: date | None = Query(None, description="Any day of the month; the current month when left out"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """The month's net total per category, subcategories on their own."""
    first = month_start(month or today())
    totals = net_by_category(db, user.id, first)
    return CategoryTotals(
        currency=get_settings().reference_currency,
        month=first,
        categories=[CategoryTotalRead(category_id=category_id, total=total) for category_id, total in totals.items()],
    )


@router.get("/settings", response_model=CashflowSettingsRead)
def get_cashflow_settings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return CashflowSettingsRead(low_balance_buffer=low_balance_buffer(db, user.id))


@router.put("/settings", response_model=CashflowSettingsRead)
def update_cashflow_settings(
    payload: CashflowSettingsUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """The low-balance buffer: Pulse warns when a cash account is projected to go below it."""
    set_low_balance_buffer(db, user.id, payload.low_balance_buffer)
    return CashflowSettingsRead(low_balance_buffer=low_balance_buffer(db, user.id))
