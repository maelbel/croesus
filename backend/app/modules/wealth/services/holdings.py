"""What a net worth or Insights computation runs over: a set of accounts and liabilities, and the
person viewing it.

The accounts and liabilities can come from more than one owner (household scope, #173). What stays
personal — the viewer's settings, Cash flow, contribution and transfer links — is looked up by
`user_id`, never through the id lists.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.modules.wealth.models import Account, Liability


@dataclass(frozen=True)
class Holdings:
    user_id: int  # the viewer
    account_ids: tuple[int, ...]
    liability_ids: tuple[int, ...]


def holdings_for(db: Session, user_id: int) -> Holdings:
    """Everything the user owns, shared or not."""
    accounts = db.query(Account.id).filter(Account.user_id == user_id).order_by(Account.id)
    liabilities = db.query(Liability.id).filter(Liability.user_id == user_id).order_by(Liability.id)
    return Holdings(user_id, tuple(i for (i,) in accounts), tuple(i for (i,) in liabilities))
