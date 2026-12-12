"""Per-user ownership of user data.

Every table holding a user's data mixes in `Owned`, and routes reach those rows only through
`scoped` / `get_owned_or_404`, so a forgotten filter cannot expose another owner's rows.
Another owner's row is reported as 404, never 403, so ids can't be probed.
"""

import logging

from fastapi import HTTPException
from sqlalchemy import ForeignKey, Table, func, select, update
from sqlalchemy.orm import Mapped, Query, Session, declared_attr, mapped_column

from app.core.database import Base
from app.core.household import household_exists
from app.core.users import User

logger = logging.getLogger(__name__)


class Owned:
    """Mixin adding the non-null owner column. Never exposed in API responses."""

    @declared_attr
    def user_id(cls) -> Mapped[int]:
        return mapped_column(ForeignKey("users.id"), index=True)


def scoped[ModelT: Owned](db: Session, model: type[ModelT], user: User) -> Query[ModelT]:
    return db.query(model).filter(model.user_id == user.id)


def get_owned_or_404[ModelT: Owned](
    db: Session, model: type[ModelT], item_id: int, user: User, entity_name: str
) -> ModelT:
    item = scoped(db, model, user).filter(model.id == item_id).first()
    if item is None:
        raise HTTPException(status_code=404, detail=f"{entity_name} not found")
    return item


def _owned_tables() -> list[Table]:
    return [
        table
        for table in Base.metadata.sorted_tables
        if "user_id" in table.c and table.name != User.__tablename__
    ]


def _owns_any_row(db: Session, user_id: int) -> bool:
    return any(
        db.execute(select(func.count()).select_from(t).where(t.c.user_id == user_id)).scalar()
        for t in _owned_tables()
    )


def adopt_single_owner_data(db: Session, owner: User) -> None:
    """Keeps a single-owner instance's data visible when its auth configuration changes.

    Turning login on (or off, or renaming the admin) changes which user requests resolve to,
    and that user would otherwise start with nothing. If `owner` owns no rows and exactly one
    other user owns data, that data moves to `owner`. Never runs once two users own data, so
    it can't merge separate owners together, nor on an instance that has ever had a household
    (#204): a member's data must never move to an admin who has none yet.
    """
    if household_exists(db) or _owns_any_row(db, owner.id):
        return

    previous_owners = {
        user_id
        for t in _owned_tables()
        for user_id in db.execute(select(t.c.user_id).where(t.c.user_id != owner.id).distinct()).scalars()
    }
    if len(previous_owners) != 1:
        return

    previous_owner_id = previous_owners.pop()
    for t in _owned_tables():
        db.execute(update(t).where(t.c.user_id == previous_owner_id).values(user_id=owner.id))
    db.commit()
    logger.warning(
        "Moved all data from user id %s to %r: this instance's auth configuration changed and "
        "its data now belongs to the newly configured owner.",
        previous_owner_id,
        owner.username,
    )
