"""Splitting one transaction across categories.

A split transaction's parts each have a category and an amount, and add up to the transaction's
amount to the cent. The transaction keeps its largest part's category as its own (set by hand, so
rules leave it alone): everything that looks at one category per transaction — the category
filter, payees, the Uncategorized count — keeps treating it sensibly. What adds up spending by
category reads `category_lines`, where a split transaction counts as its parts.
"""

from dataclasses import dataclass
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.core.users import User
from app.modules.cashflow.models import CategorySource, Transaction, TransactionSplit
from app.modules.cashflow.services.categories import require_category
from app.platform.events import TRANSACTION_CATEGORIZED, publish

CENT = Decimal("0.01")


@dataclass(frozen=True)
class Part:
    category_id: int | None
    amount: Decimal


def parts_of(db: Session, user_id: int, transaction_ids: list[int]) -> dict[int, list[Part]]:
    """Each split transaction's parts, largest first (transactions that aren't split are absent)."""
    if not transaction_ids:
        return {}
    rows = (
        db.query(TransactionSplit)
        .filter(TransactionSplit.user_id == user_id, TransactionSplit.transaction_id.in_(transaction_ids))
        .order_by(TransactionSplit.id)
    )
    parts: dict[int, list[Part]] = {}
    for row in rows:
        parts.setdefault(row.transaction_id, []).append(Part(row.category_id, row.amount))
    return {key: sorted(value, key=lambda part: abs(part.amount), reverse=True) for key, value in parts.items()}


def check_parts(db: Session, user: User, transaction: Transaction, parts: list[Part]) -> None:
    """At least two parts, none zero, each on the transaction's side of zero, in the user's own
    categories, adding up to its amount to the cent. Raises a 422 (or a 404 for a category)."""
    if len(parts) < 2:
        raise HTTPException(status_code=422, detail="A split needs at least two parts.")
    for part in parts:
        if part.amount == 0 or (part.amount > 0) != (transaction.amount > 0):
            raise HTTPException(status_code=422, detail="Each part must be on the same side of zero as the transaction.")
        if part.amount.quantize(CENT) != part.amount:
            raise HTTPException(status_code=422, detail="Amounts are in cents.")
        if part.category_id is not None:
            require_category(db, user, part.category_id)
    total = sum((part.amount for part in parts), Decimal(0))
    if total != transaction.amount:
        raise HTTPException(
            status_code=422, detail=f"The parts add up to {total}, not to the transaction's {transaction.amount}."
        )


def set_split(db: Session, user: User, transaction: Transaction, parts: list[Part]) -> None:
    """Replace the transaction's parts; its own category becomes the largest part's, by hand."""
    check_parts(db, user, transaction, parts)
    _delete_parts(db, user.id, transaction.id)
    for part in parts:
        db.add(TransactionSplit(user_id=user.id, transaction_id=transaction.id, category_id=part.category_id, amount=part.amount))
    largest = max(parts, key=lambda part: abs(part.amount))
    transaction.category_id, transaction.category_source = largest.category_id, CategorySource.MANUAL
    db.flush()
    publish(db, TRANSACTION_CATEGORIZED, user_id=user.id, transaction_id=transaction.id)


def remove_split(db: Session, user_id: int, transaction_ids: list[int]) -> None:
    """Undo these transactions' splits; each keeps the category it has (its largest part's)."""
    if transaction_ids:
        _delete_parts(db, user_id, *transaction_ids)


def keep_split_consistent(db: Session, transaction: Transaction) -> None:
    """After an edit: a new amount, or a category picked for the whole transaction, ends the split
    (its parts would no longer describe it)."""
    parts = parts_of(db, transaction.user_id, [transaction.id]).get(transaction.id)
    if not parts:
        return
    if sum(part.amount for part in parts) != transaction.amount or transaction.category_id != parts[0].category_id:
        remove_split(db, transaction.user_id, [transaction.id])


def delete_parts_where(db: Session, user_id: int, *conditions) -> None:
    """Delete the parts of the transactions matching `conditions`, before those transactions go.
    Explicit, not left to the foreign key: SQLite doesn't enforce ON DELETE, and a reused
    transaction id would otherwise pick up stray parts."""
    ids = select(Transaction.id).where(Transaction.user_id == user_id, *conditions)
    db.query(TransactionSplit).filter(
        TransactionSplit.user_id == user_id, TransactionSplit.transaction_id.in_(ids)
    ).delete(synchronize_session=False)


def _delete_parts(db: Session, user_id: int, *transaction_ids: int) -> None:
    # Explicit, not left to the foreign key: SQLite doesn't enforce ON DELETE.
    db.query(TransactionSplit).filter(
        TransactionSplit.user_id == user_id, TransactionSplit.transaction_id.in_(transaction_ids)
    ).delete(synchronize_session=False)


def category_lines(user_id: int):
    """The user's transactions as category lines: a split transaction is one line per part (its
    part's category and amount), any other is one line with its own. Columns: transaction_id,
    account_id, date, category_id, amount. Sums by category read this instead of `transactions`."""
    split = TransactionSplit.id.isnot(None)
    return (
        select(
            Transaction.id.label("transaction_id"),
            Transaction.account_id.label("account_id"),
            Transaction.date.label("date"),
            case((split, TransactionSplit.category_id), else_=Transaction.category_id).label("category_id"),
            case((split, TransactionSplit.amount), else_=Transaction.amount).label("amount"),
        )
        .select_from(Transaction)
        .outerjoin(TransactionSplit, TransactionSplit.transaction_id == Transaction.id)
        .where(Transaction.user_id == user_id)
        .subquery("category_lines")
    )
