"""What a net worth or Insights computation runs over: a set of accounts and liabilities, and the
person viewing it.

The accounts and liabilities can come from more than one owner (household scope, #173). What stays
personal — the viewer's settings, Cash flow, contribution and transfer links — is looked up by
`user_id`, never through the id lists.
"""

from dataclasses import dataclass

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core.household import Scope, household_user_ids
from app.modules.wealth.models import Account, Liability


@dataclass(frozen=True)
class Holdings:
    user_id: int  # the viewer
    account_ids: tuple[int, ...]
    liability_ids: tuple[int, ...]


def holdings_for(db: Session, user_id: int, scope: Scope = Scope.MINE) -> Holdings:
    """Mine: everything the user owns, shared or not. Household: that, plus what the other members
    of their household share (#205)."""
    others = [i for i in household_user_ids(db, user_id) if i != user_id] if scope == Scope.HOUSEHOLD else []

    def ids(model) -> tuple[int, ...]:
        visible = model.user_id == user_id
        if others:
            visible = or_(visible, and_(model.shared.is_(True), model.user_id.in_(others)))
        return tuple(i for (i,) in db.query(model.id).filter(visible).order_by(model.id))

    return Holdings(user_id, ids(Account), ids(Liability))

