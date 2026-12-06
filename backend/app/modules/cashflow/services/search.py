"""Finding a user's transactions: the list screen and the Assistant's `transactions` tool."""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.modules.cashflow.models import Transaction
from app.modules.cashflow.services.transfers import not_spending_ids_select

_LIKE_ESCAPE = "\\"


def _escape_like(text: str) -> str:
    for char in (_LIKE_ESCAPE, "%", "_"):
        text = text.replace(char, _LIKE_ESCAPE + char)
    return text


@dataclass(frozen=True)
class TransactionSearch:
    account_id: int | None = None
    date_from: date | None = None
    date_to: date | None = None  # inclusive
    search: str | None = None  # in the label, the cleaned label or the note
    category_id: int | None = None  # only this category, not its subcategories
    uncategorized: bool = False  # the inbox
    payee_id: int | None = None


def search_transactions(
    db: Session, user_id: int, criteria: TransactionSearch, limit: int, offset: int = 0
) -> list[Transaction]:
    """Newest first."""
    query = db.query(Transaction).filter(Transaction.user_id == user_id)
    if criteria.account_id is not None:
        query = query.filter(Transaction.account_id == criteria.account_id)
    if criteria.date_from is not None:
        query = query.filter(Transaction.date >= criteria.date_from)
    if criteria.date_to is not None:
        query = query.filter(Transaction.date <= criteria.date_to)
    if criteria.category_id is not None:
        query = query.filter(Transaction.category_id == criteria.category_id)
    if criteria.payee_id is not None:
        query = query.filter(Transaction.payee_id == criteria.payee_id)
    if criteria.uncategorized:
        # The inbox: transfers between your own accounts and contributions need no category.
        query = query.filter(Transaction.category_id.is_(None), Transaction.id.notin_(not_spending_ids_select(user_id)))
    if criteria.search and criteria.search.strip():
        pattern = f"%{_escape_like(criteria.search.strip())}%"
        query = query.filter(
            or_(
                Transaction.label.ilike(pattern, escape=_LIKE_ESCAPE),
                Transaction.label_clean.ilike(pattern, escape=_LIKE_ESCAPE),
                Transaction.note.ilike(pattern, escape=_LIKE_ESCAPE),
            )
        )
    return query.order_by(Transaction.date.desc(), Transaction.id.desc()).offset(offset).limit(limit).all()
