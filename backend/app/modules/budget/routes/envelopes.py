"""Envelopes. Written out rather than built with make_crud_router because every response carries
the amount derived from linked categories (see services/linked_envelopes.py); the paths, the
owner scoping and the link cleanup on delete are the same."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.users import User
from app.modules.budget.models.envelope import Envelope
from app.modules.budget.schemas.envelope import (
    EnvelopeCreate,
    EnvelopeMonth,
    EnvelopeRead,
    EnvelopeUpdate,
)
from app.modules.budget.services.linked_envelopes import (
    EnvelopeView,
    envelope_views,
    linked_categories,
    set_linked_categories,
    spending_by_month,
    transactions_this_month,
)
from app.modules.budget.services.month_plan import (
    first_of_month,
    remove_plans_of,
    set_planned,
)
from app.modules.cashflow.schemas.transaction import TransactionRead
from app.modules.cashflow.services.recurring import today
from app.modules.cashflow.services.transfers import annotate
from app.platform.links import remove_links_of

router = APIRouter(prefix="/envelopes", tags=["envelopes"])

_NEEDS_TARGET = "An envelope filled by categories needs a monthly target."
_AMOUNT_IS_DERIVED = "This envelope follows its categories: its amount can't be typed by hand. Unlink them first."


def _read(view: EnvelopeView) -> EnvelopeRead:
    envelope = view.envelope
    return EnvelopeRead(
        id=envelope.id,
        name=envelope.name,
        target_amount=view.target,
        current_amount=view.current_amount,
        color=envelope.color,
        icon=envelope.icon,
        category_ids=view.category_ids,
        linked=view.linked,
        spent_this_month=view.spent_this_month,
        created_at=envelope.created_at,
        updated_at=envelope.updated_at,
    )


def _plan_this_month(db: Session, user: User, envelope: Envelope, target: Decimal | None) -> None:
    """The target typed on the envelope is this month's planned amount."""
    month = first_of_month(today())
    set_planned(db, user.id, month, envelope, target, current_month=month)


def _read_one(db: Session, user: User, envelope: Envelope) -> EnvelopeRead:
    return _read(envelope_views(db, user.id, [envelope], today())[0])


@router.get("", response_model=list[EnvelopeRead])
def list_envelopes(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    envelopes = scoped(db, Envelope, user).order_by(Envelope.name).all()
    return [_read(view) for view in envelope_views(db, user.id, envelopes, today())]


@router.get("/{envelope_id}/transactions", response_model=list[TransactionRead])
def envelope_transactions(envelope_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """This month's transactions in the envelope's categories: what filled it, newest first.
    Empty for an envelope kept by hand."""
    envelope = get_owned_or_404(db, Envelope, envelope_id, user, "Envelope")
    category_ids = linked_categories(db, user.id, [envelope.id]).get(envelope.id, [])
    return annotate(db, user.id, transactions_this_month(db, user.id, category_ids, today()))


@router.get("/{envelope_id}/history", response_model=list[EnvelopeMonth])
def envelope_history(
    envelope_id: int,
    months: int = Query(3, ge=1, le=24, description="How many months, this one included"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """What the envelope spent each month, oldest first, this month last; zero for every month of
    an envelope kept by hand."""
    envelope = get_owned_or_404(db, Envelope, envelope_id, user, "Envelope")
    category_ids = linked_categories(db, user.id, [envelope.id]).get(envelope.id, [])
    return [EnvelopeMonth(month=month, spent=spent) for month, spent in spending_by_month(db, user.id, category_ids, months, today())]


@router.post("", response_model=EnvelopeRead, status_code=201)
def create_envelope(payload: EnvelopeCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    fields = payload.model_dump(exclude={"category_ids"})
    if payload.category_ids:
        if payload.target_amount is None:
            raise HTTPException(status_code=422, detail=_NEEDS_TARGET)
        if "current_amount" in payload.model_fields_set:
            raise HTTPException(status_code=422, detail=_AMOUNT_IS_DERIVED)
    envelope = Envelope(**fields, user_id=user.id)
    db.add(envelope)
    db.flush()
    if envelope.target_amount is not None:
        _plan_this_month(db, user, envelope, envelope.target_amount)
    if payload.category_ids:
        set_linked_categories(db, user, envelope, payload.category_ids)
    db.commit()
    db.refresh(envelope)
    return _read_one(db, user, envelope)


@router.patch("/{envelope_id}", response_model=EnvelopeRead)
def update_envelope(
    envelope_id: int, payload: EnvelopeUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    envelope = get_owned_or_404(db, Envelope, envelope_id, user, "Envelope")
    fields = payload.model_dump(exclude_unset=True)
    category_ids = fields.pop("category_ids", None)
    linked_after = category_ids if category_ids is not None else linked_categories(db, user.id, [envelope.id]).get(envelope.id, [])
    if linked_after:
        if fields.get("current_amount") is not None:
            raise HTTPException(status_code=422, detail=_AMOUNT_IS_DERIVED)
        if fields.get("target_amount", envelope.target_amount) is None:
            raise HTTPException(status_code=422, detail=_NEEDS_TARGET)
    for field, value in fields.items():
        setattr(envelope, field, value)
    if "target_amount" in fields:
        _plan_this_month(db, user, envelope, envelope.target_amount)
    if category_ids is not None:
        set_linked_categories(db, user, envelope, category_ids)
    db.commit()
    db.refresh(envelope)
    return _read_one(db, user, envelope)


@router.delete("/{envelope_id}", status_code=204)
def delete_envelope(envelope_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    envelope = get_owned_or_404(db, Envelope, envelope_id, user, "Envelope")
    remove_links_of(db, user.id, ("envelope", envelope.id))
    remove_plans_of(db, user.id, envelope.id)
    db.delete(envelope)
    db.commit()
