from datetime import date as DateValue
from datetime import datetime
from decimal import Decimal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.crud_router import make_crud_router
from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.household import get_readable_or_404
from app.core.ownership import get_owned_or_404
from app.core.users import User
from app.modules.wealth.models.account import Account
from app.modules.wealth.models.liability import Liability
from app.modules.wealth.models.liability_balance import (
    DERIVED_BALANCE_NOTE,
    LiabilityBalance,
)
from app.modules.wealth.schemas.liability import (
    LiabilityCreate,
    LiabilityRead,
    LiabilityUpdate,
)
from app.modules.wealth.services.liability_balances import (
    mirror_latest_balance,
    record_manual_balance,
)
from app.platform.events import LIABILITY_BALANCE_RECORDED, publish


def _latest_amount(db: Session, liability: Liability) -> Decimal | None:
    latest = (
        db.query(LiabilityBalance)
        .filter(LiabilityBalance.liability_id == liability.id)
        .order_by(LiabilityBalance.date.desc(), LiabilityBalance.id.desc())
        .first()
    )
    return latest.amount if latest else None


def _after_write(db: Session, item: Liability, action: str) -> None:
    """Keep the balance history in step with the loan: a remaining amount typed on create or edit
    is recorded as today's manual balance (it differs from the latest entry only when the user
    changed it). The ledger then recomputes balances derived from repayments."""
    if action == "delete":
        # Explicit: SQLite doesn't enforce the foreign key's ON DELETE CASCADE.
        db.query(LiabilityBalance).filter(LiabilityBalance.liability_id == item.id).delete(synchronize_session=False)
        publish(db, LIABILITY_BALANCE_RECORDED, user_id=item.user_id, liability_id=item.id)
        return
    if action == "create" or _latest_amount(db, item) != item.remaining_amount:
        record_manual_balance(db, item, item.remaining_amount)
        publish(db, LIABILITY_BALANCE_RECORDED, user_id=item.user_id, liability_id=item.id)


def _check_linked_account(db: Session, fields: dict, user: User) -> None:
    """A loan can only be linked to one of the user's own accounts."""
    if fields.get("linked_account_id") is not None:
        get_owned_or_404(db, Account, fields["linked_account_id"], user, "Account")


router = make_crud_router(
    prefix="/liabilities",
    tag="liabilities",
    model=Liability,
    create_schema=LiabilityCreate,
    update_schema=LiabilityUpdate,
    read_schema=LiabilityRead,
    entity_name="Liability",
    order_by=Liability.name,
    validate_write=_check_linked_account,
    after_write=_after_write,
    shared_via=(Liability, None),
)


class BalanceCreate(BaseModel):
    date: DateValue
    amount: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    note: str | None = Field(default=None, max_length=200)


class BalanceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    date: DateValue
    amount: Decimal
    note: str | None
    derived: bool
    created_at: datetime


def _read(entry: LiabilityBalance) -> BalanceRead:
    return BalanceRead(
        id=entry.id,
        date=entry.date,
        amount=entry.amount,
        note=None if entry.note == DERIVED_BALANCE_NOTE else entry.note,
        derived=entry.note == DERIVED_BALANCE_NOTE,
        created_at=entry.created_at,
    )


def _changed(db: Session, liability: Liability) -> None:
    mirror_latest_balance(db, liability)
    publish(db, LIABILITY_BALANCE_RECORDED, user_id=liability.user_id, liability_id=liability.id)
    db.commit()


@router.get("/{liability_id}/balances", response_model=list[BalanceRead])
def list_balances(liability_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The loan's balance over time, newest first: entries typed by hand, and entries derived
    from repayments (`derived`). Readable on another member's shared loan (#205)."""
    liability = get_readable_or_404(db, Liability, liability_id, user, "Liability")
    entries = (
        db.query(LiabilityBalance)
        .filter(LiabilityBalance.liability_id == liability.id)
        .order_by(LiabilityBalance.date.desc(), LiabilityBalance.id.desc())
    )
    return [_read(entry) for entry in entries]


@router.post("/{liability_id}/balances", response_model=BalanceRead, status_code=201)
def add_balance(
    liability_id: int, payload: BalanceCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """Record the loan's balance on a day by hand. Repayments after it count from there."""
    liability = get_owned_or_404(db, Liability, liability_id, user, "Liability")
    entry = LiabilityBalance(
        user_id=user.id, liability_id=liability.id, date=payload.date, amount=payload.amount, note=payload.note
    )
    db.add(entry)
    db.flush()
    _changed(db, liability)
    db.refresh(entry)
    return _read(entry)


@router.delete("/{liability_id}/balances/{balance_id}", status_code=204)
def delete_balance(
    liability_id: int, balance_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """Delete a balance typed by hand (derived ones follow the repayments)."""
    liability = get_owned_or_404(db, Liability, liability_id, user, "Liability")
    entry = get_owned_or_404(db, LiabilityBalance, balance_id, user, "Balance")
    if entry.liability_id != liability.id:
        raise HTTPException(status_code=404, detail="Balance not found")
    if entry.note == DERIVED_BALANCE_NOTE:
        raise HTTPException(status_code=422, detail="This balance follows the repayments: unlink a repayment instead.")
    manual_left = (
        db.query(LiabilityBalance)
        .filter(
            LiabilityBalance.liability_id == liability.id,
            LiabilityBalance.id != entry.id,
            (LiabilityBalance.note.is_(None)) | (LiabilityBalance.note != DERIVED_BALANCE_NOTE),
        )
        .count()
    )
    if manual_left == 0:
        raise HTTPException(status_code=422, detail="A loan keeps at least one balance typed by hand.")
    db.delete(entry)
    db.flush()
    _changed(db, liability)
