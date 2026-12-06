from datetime import date

from fastapi import Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.crud_router import make_crud_router
from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.users import User
from app.modules.cashflow.models import CategorySource, Payee, Transaction
from app.modules.cashflow.schemas.category import BulkCategorize, TransferPair
from app.modules.cashflow.schemas.transaction import (
    SplitUpdate,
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
from app.modules.cashflow.services.search import TransactionSearch, search_transactions
from app.modules.cashflow.services.splits import (
    Part,
    keep_split_consistent,
    remove_split,
    set_split,
)
from app.modules.cashflow.services.transfers import (
    annotate,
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
        remove_split(db, item.user_id, [item.id])
        resync_all_liabilities(db, item.user_id)  # in case it was a repayment
        return
    repaid = targets(db, item.user_id, REPAYMENT, [item.id]).get(item.id)
    if repaid is not None:
        resync_liability(db, item.user_id, repaid)
    if action == "update":
        keep_split_consistent(db, item)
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
    criteria = TransactionSearch(
        account_id=account_id,
        date_from=date_from,
        date_to=date_to,
        search=search,
        category_id=category_id,
        uncategorized=uncategorized,
        payee_id=payee_id,
    )
    rows = search_transactions(db, user.id, criteria, limit, offset)
    return annotate(db, user.id, rows)


@router.get("/{transaction_id}", response_model=TransactionRead)
def get_transaction(transaction_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """One transaction, with its links as in the list (e.g. to open a link to it on its own month)."""
    transaction = get_owned_or_404(db, Transaction, transaction_id, user, "Transaction")
    return annotate(db, user.id, [transaction])[0]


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
    # One category for the whole transaction: no longer split.
    remove_split(db, user.id, [transaction.id for transaction in transactions])
    db.flush()
    for transaction in transactions:
        publish(db, TRANSACTION_CATEGORIZED, user_id=user.id, transaction_id=transaction.id)
    db.commit()
    return annotate(db, user.id, sorted(transactions, key=lambda t: (t.date, t.id), reverse=True))


@router.put("/{transaction_id}/split", response_model=TransactionRead)
def split_transaction(
    transaction_id: int, payload: SplitUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """Split the transaction across categories (replacing any earlier split). The parts must add
    up to its amount; its own category becomes the largest part's, as if chosen by hand."""
    transaction = get_owned_or_404(db, Transaction, transaction_id, user, "Transaction")
    set_split(db, user, transaction, [Part(part.category_id, part.amount) for part in payload.parts])
    db.commit()
    return annotate(db, user.id, [transaction])[0]


@router.delete("/{transaction_id}/split", status_code=204)
def unsplit_transaction(transaction_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Undo the split: the transaction keeps one category, its largest part's."""
    get_owned_or_404(db, Transaction, transaction_id, user, "Transaction")
    remove_split(db, user.id, [transaction_id])
    db.commit()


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
