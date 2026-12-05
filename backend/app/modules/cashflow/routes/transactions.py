from datetime import date

from fastapi import Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.crud_router import make_crud_router
from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.users import User
from app.modules.cashflow.models import CategorySource, Payee, Transaction
from app.modules.cashflow.schemas.category import BulkCategorize, TransferPair
from app.modules.cashflow.schemas.transaction import (
    TransactionCreate,
    TransactionRead,
    TransactionUpdate,
)
from app.modules.cashflow.services.allocations import (
    REPAYMENT,
    resync_all_liabilities,
    resync_liability,
    targets,
)
from app.modules.cashflow.services.categories import require_category
from app.modules.cashflow.services.ledger import (
    require_cash_account,
    sync_ledger_valuations,
)
from app.modules.cashflow.services.payees import assign_payees
from app.modules.cashflow.services.recurring import match_payments
from app.modules.cashflow.services.transfers import (
    annotate,
    not_spending_ids_select,
    pair_by_hand,
    pair_transfers,
    paired_ids,
    unpair,
)
from app.platform.events import TRANSACTION_CATEGORIZED, publish


def _validate(db: Session, fields: dict, user: User) -> None:
    """The account must be a cash account of the user. A category given here is a choice by
    hand: it's marked so, and rules leave it alone."""
    if "account_id" in fields:
        require_cash_account(db, user, fields["account_id"])
    if "category_id" in fields:
        if fields["category_id"] is not None:
            require_category(db, user, fields["category_id"])
            fields["category_source"] = CategorySource.MANUAL
        else:
            fields["category_source"] = None
    if fields.get("payee_id") is not None:
        get_owned_or_404(db, Payee, fields["payee_id"], user, "Payee")


def _after_write(db: Session, item: Transaction, action: str) -> None:
    sync_ledger_valuations(db, item.account_id)
    if action == "delete":
        resync_all_liabilities(db, item.user_id)  # in case it was a repayment
        return
    repaid = targets(db, item.user_id, REPAYMENT, [item.id]).get(item.id)
    if repaid is not None:
        resync_liability(db, item.user_id, repaid)
    if item.category_source == CategorySource.MANUAL:
        publish(db, TRANSACTION_CATEGORIZED, user_id=item.user_id, transaction_id=item.id)
    if action == "create":
        assign_payees(db, item.user_id, [item.id])
    # An edited amount can break a transfer; a new or edited transaction can complete one.
    other_id = paired_ids(db, item.user_id, [item.id]).get(item.id)
    if other_id is not None and db.get(Transaction, other_id).amount != -item.amount:
        unpair(db, item.user_id, item.id)
        other_id = None
    if other_id is None:
        pair_transfers(db, item.user_id, [item.id])
    if action == "create":
        match_payments(db, item.user_id, [item.id])
    annotate(db, item.user_id, [item])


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
    validate_write=_validate,
    after_write=_after_write,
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
    category_id: int | None = Query(None, description="Only this category (not its subcategories)"),
    uncategorized: bool = Query(False, description="Only transactions without a category: the inbox"),
    payee_id: int | None = Query(None),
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
    if category_id is not None:
        query = query.filter(Transaction.category_id == category_id)
    if payee_id is not None:
        query = query.filter(Transaction.payee_id == payee_id)
    if uncategorized:
        # The inbox: transfers between your own accounts and contributions need no category.
        query = query.filter(Transaction.category_id.is_(None), Transaction.id.notin_(not_spending_ids_select(user.id)))
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        query = query.filter(
            or_(
                Transaction.label.ilike(pattern, escape=_LIKE_ESCAPE),
                Transaction.label_clean.ilike(pattern, escape=_LIKE_ESCAPE),
                Transaction.note.ilike(pattern, escape=_LIKE_ESCAPE),
            )
        )
    rows = query.order_by(Transaction.date.desc(), Transaction.id.desc()).offset(offset).limit(limit).all()
    return annotate(db, user.id, rows)


@router.post("/categorize", response_model=list[TransactionRead])
def categorize_transactions(
    payload: BulkCategorize, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """Set the category of several transactions by hand (the inbox's fast path), or clear it with
    null so rules apply again."""
    if payload.category_id is not None:
        require_category(db, user, payload.category_id)
    transactions = scoped(db, Transaction, user).filter(Transaction.id.in_(payload.transaction_ids)).all()
    if len(transactions) != len(set(payload.transaction_ids)):
        raise HTTPException(status_code=404, detail="Transaction not found")
    source = CategorySource.MANUAL if payload.category_id is not None else None
    for transaction in transactions:
        transaction.category_id, transaction.category_source = payload.category_id, source
    db.flush()
    for transaction in transactions:
        publish(db, TRANSACTION_CATEGORIZED, user_id=user.id, transaction_id=transaction.id)
    db.commit()
    return annotate(db, user.id, sorted(transactions, key=lambda t: (t.date, t.id), reverse=True))


@router.post("/{transaction_id}/transfer", response_model=list[TransactionRead])
def pair_transfer(
    transaction_id: int, payload: TransferPair, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """Mark two transactions as one transfer between your accounts (same amount, one out and one
    in). Returns both."""
    first = get_owned_or_404(db, Transaction, transaction_id, user, "Transaction")
    second = get_owned_or_404(db, Transaction, payload.with_transaction_id, user, "Transaction")
    pair_by_hand(db, user.id, first, second)
    db.commit()
    return annotate(db, user.id, [first, second])


@router.delete("/{transaction_id}/transfer", status_code=204)
def unpair_transfer(transaction_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Undo a transfer: both transactions count as income and spending again."""
    get_owned_or_404(db, Transaction, transaction_id, user, "Transaction")
    unpair(db, user.id, transaction_id)
    db.commit()
