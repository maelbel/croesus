"""Households: people on the same instance, each with their own login, who can share accounts and
loans with each other (#173). This module only knows who belongs to which household; what they
share is decided per account and loan (#205).

A user belongs to at most one household. A household is created by the first invite its creator
sends, and that creator is its `owner`: the only one who can rename it or remove other members.
When its last member leaves, its invites go but the household row stays, empty: an instance that has
ever had a household never runs ownership adoption again (see ownership.adopt_single_owner_data).

None of these tables is `Owned`: they aren't one user's data, and ownership adoption must never
move them (see ownership._owned_tables).
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from fastapi import HTTPException
from sqlalchemy import DateTime, ForeignKey, String, func, select, update
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.database import Base
from app.core.users import User

INVITE_VALID_FOR = timedelta(days=7)


class HouseholdRole(StrEnum):
    OWNER = "owner"
    MEMBER = "member"


class Household(Base):
    __tablename__ = "households"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str | None] = mapped_column(String(100), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: _now())


class HouseholdMember(Base):
    __tablename__ = "household_members"

    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    role: Mapped[str] = mapped_column(String(10))
    joined_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: _now())


class HouseholdInvite(Base):
    __tablename__ = "household_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # SHA-256 of the token: the token itself is shown once, to whoever creates the invite.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: _now())
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    used_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)


def _now() -> datetime:
    """Naive UTC, like every other timestamp column."""
    return datetime.now(UTC).replace(tzinfo=None)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def membership_of(db: Session, user_id: int) -> HouseholdMember | None:
    return db.query(HouseholdMember).filter(HouseholdMember.user_id == user_id).first()


def household_exists(db: Session) -> bool:
    return db.execute(select(func.count()).select_from(Household)).scalar() > 0


def _pending(query, now: datetime):
    return query.filter(
        HouseholdInvite.used_at.is_(None), HouseholdInvite.revoked_at.is_(None), HouseholdInvite.expires_at > now
    )


def pending_invites(db: Session, household_id: int) -> list[HouseholdInvite]:
    query = db.query(HouseholdInvite).filter(HouseholdInvite.household_id == household_id)
    return _pending(query, _now()).order_by(HouseholdInvite.created_at).all()


def find_pending_invite(db: Session, token: str) -> HouseholdInvite | None:
    """The invite this token opens, if it can still be used."""
    query = db.query(HouseholdInvite).filter(HouseholdInvite.token_hash == hash_token(token))
    return _pending(query, _now()).first()


def pending_invite(db: Session, invite_id: int) -> HouseholdInvite | None:
    """The invite with this id, if it can still be used."""
    return _pending(db.query(HouseholdInvite).filter(HouseholdInvite.id == invite_id), _now()).first()


@dataclass(frozen=True)
class CreatedInvite:
    invite: HouseholdInvite
    token: str


def create_invite(db: Session, user: User) -> CreatedInvite:
    """An invite to the user's household, creating the household (with them as owner) if they have none."""
    membership = membership_of(db, user.id)
    if membership is None:
        household = Household()
        db.add(household)
        db.flush()
        membership = HouseholdMember(household_id=household.id, user_id=user.id, role=HouseholdRole.OWNER)
        db.add(membership)
    token = secrets.token_urlsafe(32)
    now = _now()
    invite = HouseholdInvite(
        household_id=membership.household_id, created_by=user.id, token_hash=hash_token(token),
        created_at=now, expires_at=now + INVITE_VALID_FOR,
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)
    return CreatedInvite(invite, token)


def check_can_join(db: Session, token: str, user_id: int | None) -> HouseholdInvite:
    """The invite, or the HTTP error that stops this join: 404 for a token that can't be used, 409 for
    a user already in a household."""
    invite = find_pending_invite(db, token)
    if invite is None:
        raise HTTPException(status_code=404, detail="Invite not found or no longer valid")
    if user_id is not None and membership_of(db, user_id) is not None:
        raise HTTPException(status_code=409, detail="Already in a household")
    return invite


def redeem_invite(db: Session, invite: HouseholdInvite, user: User) -> HouseholdMember:
    """Marks the invite used and adds the user to its household, in the caller's transaction (not
    committed). The conditional update makes a second redemption of the same token fail even when
    both requests found it pending."""
    now = _now()
    marked = db.execute(
        update(HouseholdInvite)
        .where(HouseholdInvite.id == invite.id, HouseholdInvite.used_at.is_(None), HouseholdInvite.revoked_at.is_(None),
               HouseholdInvite.expires_at > now)
        .values(used_at=now, used_by=user.id)
    ).rowcount
    if marked != 1:
        db.rollback()
        raise HTTPException(status_code=404, detail="Invite not found or no longer valid")
    member = HouseholdMember(household_id=invite.household_id, user_id=user.id, role=HouseholdRole.MEMBER)
    db.add(member)
    return member


def revoke_invite(db: Session, user: User, invite_id: int) -> None:
    """Any member revokes one of their household's pending invites."""
    membership = membership_of(db, user.id)
    invite = db.get(HouseholdInvite, invite_id)
    if membership is None or invite is None or invite.household_id != membership.household_id             or invite.used_at is not None or invite.revoked_at is not None:
        raise HTTPException(status_code=404, detail="Invite not found")
    invite.revoked_at = _now()
    db.commit()


def remove_member(db: Session, actor: User, user_id: int) -> None:
    """The owner removes a member, or a member leaves. The owner can't leave while others remain; the
    household is left empty when its last member leaves. Only the membership goes: the user and their
    data stay."""
    mine = membership_of(db, actor.id)
    theirs = membership_of(db, user_id)
    if mine is None or theirs is None or theirs.household_id != mine.household_id:
        raise HTTPException(status_code=404, detail="Member not found")
    leaving = user_id == actor.id
    if not leaving and mine.role != HouseholdRole.OWNER:
        raise HTTPException(status_code=403, detail="Only the household owner can remove members")
    others = (
        db.query(func.count(HouseholdMember.id))
        .filter(HouseholdMember.household_id == mine.household_id, HouseholdMember.user_id != user_id)
        .scalar()
    )
    if leaving and mine.role == HouseholdRole.OWNER and others:
        raise HTTPException(status_code=409, detail="Remove the other members before leaving")
    db.delete(theirs)
    if not others:
        db.query(HouseholdInvite).filter(HouseholdInvite.household_id == mine.household_id).delete()
    db.commit()
