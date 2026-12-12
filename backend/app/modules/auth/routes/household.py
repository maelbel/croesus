"""Household members and invite links (#204). Hidden (404) when auth is off: with one implicit
user there's no one to invite.

What members share is #205; joining a household shares nothing by itself.
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import household as households
from app.core.config import get_settings
from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.household import Household, HouseholdMember, HouseholdRole, membership_of
from app.core.rate_limit import auth_rate_limit, limiter
from app.core.security import create_access_token, hash_password
from app.core.users import User, get_user, shown_name
from app.modules.auth.schemas.auth import TokenResponse
from app.modules.auth.schemas.household import (
    HouseholdInviteRead,
    HouseholdMemberRead,
    HouseholdRead,
    HouseholdStatus,
    HouseholdUpdate,
    InviteCreated,
    InvitePreview,
    JoinExistingRequest,
    JoinRequest,
)


def _auth_enabled() -> None:
    if not get_settings().auth_enabled:
        raise HTTPException(status_code=404, detail="Not found")


router = APIRouter(prefix="/household", tags=["household"], dependencies=[Depends(_auth_enabled)])


def _household_read(db: Session, membership: HouseholdMember, user: User) -> HouseholdRead:
    household = db.get(Household, membership.household_id)
    rows = (
        db.query(HouseholdMember, User)
        .join(User, User.id == HouseholdMember.user_id)
        .filter(HouseholdMember.household_id == household.id)
        .order_by(HouseholdMember.joined_at, HouseholdMember.id)
        .all()
    )
    names = {u.id: shown_name(u) for _, u in rows}
    invites = households.pending_invites(db, household.id)
    missing = {i.created_by for i in invites} - names.keys()
    for u in db.query(User).filter(User.id.in_(missing)):
        names[u.id] = shown_name(u)
    return HouseholdRead(
        id=household.id,
        name=household.name,
        your_role=membership.role,
        members=[
            HouseholdMemberRead(user_id=u.id, name=names[u.id], role=m.role, is_you=u.id == user.id) for m, u in rows
        ],
        pending_invites=[
            HouseholdInviteRead(id=i.id, created_by=names[i.created_by], expires_at=i.expires_at) for i in invites
        ],
    )


def _membership_or_404(db: Session, user: User) -> HouseholdMember:
    membership = membership_of(db, user.id)
    if membership is None:
        raise HTTPException(status_code=404, detail="Not in a household")
    return membership


@router.get("", response_model=HouseholdStatus)
def get_household(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    membership = membership_of(db, user.id)
    return HouseholdStatus(household=_household_read(db, membership, user) if membership else None)


@router.patch("", response_model=HouseholdRead)
def rename_household(payload: HouseholdUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    membership = _membership_or_404(db, user)
    if membership.role != HouseholdRole.OWNER:
        raise HTTPException(status_code=403, detail="Only the household owner can rename it")
    db.get(Household, membership.household_id).name = (payload.name or "").strip() or None
    db.commit()
    return _household_read(db, membership, user)


@router.post("/invites", response_model=InviteCreated, status_code=201)
def create_invite(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """An invite link's token, valid 7 days and once. Creates your household if you have none."""
    created = households.create_invite(db, user)
    return InviteCreated(id=created.invite.id, token=created.token, expires_at=created.invite.expires_at)


@router.delete("/invites/{invite_id}", status_code=204)
def revoke_invite(invite_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    households.revoke_invite(db, user, invite_id)


@router.get("/invites/preview", response_model=InvitePreview)
@limiter.limit(auth_rate_limit)
def preview_invite(request: Request, token: str, db: Session = Depends(get_db)):
    """What an invite link opens, shown before joining. Public: the invitee has no login yet."""
    invite = households.check_can_join(db, token, None)
    return InvitePreview(
        household_name=db.get(Household, invite.household_id).name,
        invited_by=shown_name(db.get(User, invite.created_by)),
    )


@router.post("/join", response_model=TokenResponse, status_code=201)
@limiter.limit(auth_rate_limit)
def join_with_new_login(request: Request, payload: JoinRequest, db: Session = Depends(get_db)):
    """Creates a password login for the invitee and adds them to the household. Public."""
    if not get_settings().password_enabled:
        raise HTTPException(status_code=404, detail="Password login is not enabled on this instance")
    invite = households.check_can_join(db, payload.token, None)
    username = payload.username.strip()
    if not username or get_user(db, username) is not None:
        raise HTTPException(status_code=409, detail="Username already taken")
    user = User(
        username=username, password_hash=hash_password(payload.password),
        display_name=(payload.display_name or "").strip() or None,
    )
    db.add(user)
    try:
        db.flush()
        households.redeem_invite(db, invite, user)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username already taken") from None
    return TokenResponse(access_token=create_access_token(user.username))


@router.post("/join/existing", response_model=HouseholdRead)
def join_with_this_login(payload: JoinExistingRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    invite = households.check_can_join(db, payload.token, user.id)
    membership = households.redeem_invite(db, invite, user)
    try:
        db.commit()
    except IntegrityError:  # joined another household in the meantime
        db.rollback()
        raise HTTPException(status_code=409, detail="Already in a household") from None
    return _household_read(db, membership, user)


@router.delete("/members/{user_id}", status_code=204)
def remove_member(user_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The owner removes a member, or you leave (your own id). Your login and data stay yours."""
    households.remove_member(db, user, user_id)
