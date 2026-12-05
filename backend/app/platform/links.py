"""Optional cross-app references, in one table instead of a foreign key per pair of apps.

A link says "this row of one app relates to that row of another", e.g. a transaction that is a
repayment of a liability. Relationships that always exist (a valuation's account) stay real
foreign keys. Rows are named by a type string and an id; a link never outlives either end, since
make_crud_router removes a row's links when the row is deleted.
"""

import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, Index, Integer, String, UniqueConstraint, or_
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class LinkOrigin(str, enum.Enum):
    RULE = "rule"  # set by a user-defined rule
    AUTO = "auto"  # inferred by Croesus, e.g. transfer pairing
    USER = "user"  # set by hand


class Link(Owned, Base):
    __tablename__ = "links"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "source_type", "source_id", "target_type", "target_id", "kind",
            name="uq_links_edge",
        ),
        Index("ix_links_source", "source_type", "source_id"),
        Index("ix_links_target", "target_type", "target_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_type: Mapped[str] = mapped_column(String(50))
    source_id: Mapped[int] = mapped_column(Integer)
    target_type: Mapped[str] = mapped_column(String(50))
    target_id: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(50))
    origin: Mapped[LinkOrigin] = mapped_column(Enum(LinkOrigin))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


type RowRef = tuple[str, int]
"""A linked row, as (type, id), e.g. ("liability", 3)."""


def add_link(db: Session, user_id: int, source: RowRef, target: RowRef, kind: str, origin: LinkOrigin) -> Link:
    """Creates the link, or returns the existing one if the same edge is already recorded.
    Flushes but doesn't commit: the caller's transaction decides."""
    existing = (
        db.query(Link)
        .filter(
            Link.user_id == user_id,
            Link.source_type == source[0],
            Link.source_id == source[1],
            Link.target_type == target[0],
            Link.target_id == target[1],
            Link.kind == kind,
        )
        .one_or_none()
    )
    if existing is not None:
        return existing
    link = Link(
        user_id=user_id,
        source_type=source[0],
        source_id=source[1],
        target_type=target[0],
        target_id=target[1],
        kind=kind,
        origin=origin,
    )
    db.add(link)
    db.flush()
    return link


def _touching(user_id: int, row: RowRef):
    row_type, row_id = row
    return (
        Link.user_id == user_id,
        or_(
            (Link.source_type == row_type) & (Link.source_id == row_id),
            (Link.target_type == row_type) & (Link.target_id == row_id),
        ),
    )


def links_of(db: Session, user_id: int, row: RowRef) -> list[Link]:
    """Every link with `row` at either end."""
    return db.query(Link).filter(*_touching(user_id, row)).order_by(Link.id).all()


def remove_links_of(db: Session, user_id: int, row: RowRef) -> None:
    db.query(Link).filter(*_touching(user_id, row)).delete(synchronize_session=False)


def remove_links_of_many(db: Session, user_id: int, row_type: str, row_ids: list[int]) -> None:
    """remove_links_of for many rows of one type, e.g. every transaction of an undone import."""
    if not row_ids:
        return
    db.query(Link).filter(
        Link.user_id == user_id,
        or_(
            (Link.source_type == row_type) & Link.source_id.in_(row_ids),
            (Link.target_type == row_type) & Link.target_id.in_(row_ids),
        ),
    ).delete(synchronize_session=False)
