from datetime import date

from fastapi import Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.crud_router import make_crud_router
from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import scoped
from app.core.users import User
from app.modules.cashflow.models import Transaction
from app.modules.cashflow.schemas.transaction import (
    TransactionCreate,
    TransactionRead,
    TransactionUpdate,
)
from app.modules.cashflow.services.ledger import (
    require_cash_account,
    sync_ledger_valuations,
)


def _require_cash_account(db: Session, fields: dict, user: User) -> None:
    if "account_id" in fields:
        require_cash_account(db, user, fields["account_id"])


def _sync_ledger(db: Session, item: Transaction, _action: str) -> None:
    sync_ledger_valuations(db, item.account_id)


router = make_crud_router(
    prefix="/cashflow/transactions",
    tag="cashflow",
    model=Transaction,
    create_schema=TransactionCreate,
    update_schema=TransactionUpdate,
    read_schema=TransactionRead,
    entity_name="Transaction",
    order_by=Transaction.date,
    include_list=False,
    validate_write=_require_cash_account,
    after_write=_sync_ledger,
)

_LIKE_ESCAPE = "\\"


def _escape_like(text: str) -> str:
    for char in (_LIKE_ESCAPE, "%", "_"):
        text = text.replace(char, _LIKE_ESCAPE + char)
    return text


@router.get("", response_model=list[TransactionRead])
def list_transactions(
    account_id: int | None = Query(None),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    search: str | None = Query(None, max_length=200),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """The current user's transactions, newest first."""
    query = scoped(db, Transaction, user)
    if account_id is not None:
        query = query.filter(Transaction.account_id == account_id)
    if date_from is not None:
        query = query.filter(Transaction.date >= date_from)
    if date_to is not None:
        query = query.filter(Transaction.date <= date_to)
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        query = query.filter(
            or_(
                Transaction.label.ilike(pattern, escape=_LIKE_ESCAPE),
                Transaction.label_clean.ilike(pattern, escape=_LIKE_ESCAPE),
                Transaction.note.ilike(pattern, escape=_LIKE_ESCAPE),
            )
        )
    return query.order_by(Transaction.date.desc(), Transaction.id.desc()).offset(offset).limit(limit).all()
