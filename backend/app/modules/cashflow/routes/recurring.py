from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.users import User
from app.modules.cashflow.models.recurring import (
    Recurring,
    RecurringInterval,
    RecurringKind,
    RecurringStatus,
)
from app.modules.cashflow.schemas.recurring import (
    ExpectedPaymentRead,
    PriceChangeRead,
    ProjectedDayRead,
    RecurringRead,
    RecurringUpdate,
    Subscriptions,
    UpcomingRead,
)
from app.modules.cashflow.services.ledger import require_cash_account
from app.modules.cashflow.services.recurring import (
    RecurringView,
    confirm,
    delete_recurring_where,
    detect_recurring,
    dismiss,
    recurring_views,
    reschedule,
    today,
)
from app.modules.cashflow.services.upcoming import upcoming

router = APIRouter(prefix="/cashflow", tags=["cashflow"])


def _read(view: RecurringView) -> RecurringRead:
    recurring, change = view.recurring, view.last_price_change
    return RecurringRead(
        id=recurring.id,
        account_id=recurring.account_id,
        payee_id=recurring.payee_id,
        payee_name=view.payee_name,
        kind=recurring.kind,
        savings=view.savings,
        status=recurring.status,
        interval=recurring.interval,
        anchor_day=recurring.anchor_day,
        anchor_month=recurring.anchor_month,
        amount=recurring.amount,
        monthly_amount=view.monthly_amount,
        yearly_amount=view.yearly_amount,
        next_date=view.next_date,
        last_paid=view.last_paid,
        payment_dates=[day for day, _ in view.payments],
        last_price_change=PriceChangeRead(
            date=change.date, previous_amount=change.previous_amount, amount=change.amount, went_up=change.went_up
        ) if change else None,
    )


def _read_all(db: Session, user: User, recurrings: list[Recurring]) -> list[RecurringRead]:
    views = recurring_views(db, user.id, recurrings)
    return [_read(view) for view in sorted(views, key=lambda v: (v.next_date, v.payee_name.lower()))]


def _read_one(db: Session, user: User, recurring: Recurring) -> RecurringRead:
    return _read(recurring_views(db, user.id, [recurring])[0])


@router.get("/recurring", response_model=list[RecurringRead])
def list_recurring(
    status: RecurringStatus | None = None,
    account_id: int | None = None,
    payee_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Recurring payments by next due date. Dismissed ones are only listed when asked for."""
    query = scoped(db, Recurring, user)
    if status is not None:
        query = query.filter(Recurring.status == status)
    else:
        query = query.filter(Recurring.status != RecurringStatus.DISMISSED)
    if account_id is not None:
        query = query.filter(Recurring.account_id == account_id)
    if payee_id is not None:
        query = query.filter(Recurring.payee_id == payee_id)
    return _read_all(db, user, query.all())


@router.post("/recurring/detect", response_model=list[RecurringRead])
def detect(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Look through the ledger for new recurring payments. Returns the new suggestions only;
    nothing is confirmed without the user."""
    suggestions = detect_recurring(db, user.id)
    db.commit()
    return _read_all(db, user, suggestions)


@router.get("/recurring/subscriptions", response_model=Subscriptions)
def subscriptions(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Every confirmed recurring expense but savings, with its yearly cost and last price change."""
    items = [
        item
        for item in _read_all(
            db,
            user,
            scoped(db, Recurring, user).filter(
                Recurring.status == RecurringStatus.CONFIRMED, Recurring.kind == RecurringKind.EXPENSE
            ).all(),
        )
        if not item.savings
    ]
    return Subscriptions(
        items=items,
        monthly_total=sum((item.monthly_amount for item in items), start=Decimal(0)),
        yearly_total=sum((item.yearly_amount for item in items), start=Decimal(0)),
    )


@router.post("/recurring/{recurring_id}/confirm", response_model=RecurringRead)
def confirm_recurring(recurring_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Yes, it's recurring: it now counts in upcoming bills, projections and left to spend."""
    recurring = get_owned_or_404(db, Recurring, recurring_id, user, "Recurring payment")
    confirm(db, recurring)
    db.commit()
    return _read_one(db, user, recurring)


@router.post("/recurring/{recurring_id}/dismiss", response_model=RecurringRead)
def dismiss_recurring(recurring_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Not recurring: it's never suggested again."""
    recurring = get_owned_or_404(db, Recurring, recurring_id, user, "Recurring payment")
    dismiss(db, recurring)
    db.commit()
    return _read_one(db, user, recurring)


@router.patch("/recurring/{recurring_id}", response_model=RecurringRead)
def update_recurring(
    recurring_id: int, payload: RecurringUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    recurring = get_owned_or_404(db, Recurring, recurring_id, user, "Recurring payment")
    fields = payload.model_dump(exclude_unset=True)
    if "amount" in fields and fields["amount"] is not None:
        recurring.amount = fields["amount"]
    if fields.keys() & {"interval", "anchor_day", "anchor_month"}:
        interval = fields.get("interval") or recurring.interval
        default_month = recurring.anchor_month if interval is RecurringInterval.YEARLY else None
        reschedule(
            recurring,
            interval,
            fields["anchor_day"] if fields.get("anchor_day") is not None else recurring.anchor_day,
            fields.get("anchor_month", default_month),
            today(),
        )
    db.commit()
    return _read_one(db, user, recurring)


@router.delete("/recurring/{recurring_id}", status_code=204)
def delete_recurring(recurring_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Forget it altogether: detection may suggest it again (dismiss it to prevent that)."""
    recurring = get_owned_or_404(db, Recurring, recurring_id, user, "Recurring payment")
    delete_recurring_where(db, user.id, Recurring.id == recurring.id)
    db.commit()


@router.get("/upcoming", response_model=UpcomingRead)
def get_upcoming(
    account_id: int = Query(description="A checking or savings account"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Confirmed bills and income due in the next 30 days on the account, and its projected
    balance with the lowest point."""
    account = require_cash_account(db, user, account_id)
    result = upcoming(db, user.id, account, today())
    lowest = result.lowest
    return UpcomingRead(
        account_id=result.account_id,
        today=result.today,
        balance=result.balance,
        daily_spending=result.daily_spending,
        payments=[
            ExpectedPaymentRead(
                recurring_id=p.recurring_id, payee_id=p.payee_id, payee_name=p.payee_name,
                kind=p.kind, interval=p.interval, date=p.date, amount=p.amount,
            )
            for p in result.payments
        ],
        projection=[ProjectedDayRead(date=d.date, balance=d.balance) for d in result.projection],
        lowest=ProjectedDayRead(date=lowest.date, balance=lowest.balance) if lowest else None,
        next_income=result.next_income,
    )
