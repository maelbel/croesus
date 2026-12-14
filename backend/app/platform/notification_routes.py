from datetime import datetime
from email.utils import parseaddr
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.formatting import Lang
from app.core.household import Scope, membership_of
from app.core.rate_limit import auth_rate_limit, limiter
from app.core.users import User
from app.platform import desktop_notifications as desktop
from app.platform import email_notifications as email
from app.platform.notifications import (
    NotificationSettings,
    channels_for,
    registered_senders,
    send_test,
    settings_of,
    summary_scope,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationSettingsBody(BaseModel):
    weekly_summary_enabled: bool = False
    weekly_summary_day: int = Field(0, ge=0, le=6, description="0 = Monday … 6 = Sunday")
    weekly_summary_hour: int = Field(8, ge=0, le=23, description="Hour of the day, in the instance's time zone")
    weekly_summary_scope: Scope = Field(
        Scope.MINE, description="household only while you're in one; it falls back to mine when you leave it"
    )
    envelope_overspent_enabled: bool = False
    stale_valuation_enabled: bool = False
    stale_valuation_days: Literal[30, 60, 90] = 60


class NotificationSettingsRead(NotificationSettingsBody):
    channels: list[str] = Field(
        description="The channels that can reach you now. Empty: nothing is sent yet, but the choices are kept"
    )
    email_available: bool = Field(description="Whether this server can send e-mail (its admin configured SMTP)")
    email: str | None = Field(description="Your address for e-mail notifications, confirmed or not")
    email_confirmed: bool = Field(description="Nothing is sent to the address until it's confirmed")
    email_language: Lang


def _email_sender() -> email.EmailSender | None:
    """Registered at startup when the admin configured SMTP (main.py)."""
    return next((s for s in registered_senders() if isinstance(s, email.EmailSender)), None)


def _read(db: Session, user: User, settings: NotificationSettings) -> NotificationSettingsRead:
    return NotificationSettingsRead(
        channels=channels_for(db, user),
        email_available=_email_sender() is not None,
        email=settings.email,
        email_confirmed=email.confirmed_address(settings) is not None,
        email_language=email.language_of(settings),
        weekly_summary_enabled=settings.weekly_summary_enabled,
        weekly_summary_day=settings.weekly_summary_day,
        weekly_summary_hour=settings.weekly_summary_hour,
        weekly_summary_scope=summary_scope(db, settings),
        envelope_overspent_enabled=settings.envelope_overspent_enabled,
        stale_valuation_enabled=settings.stale_valuation_enabled,
        stale_valuation_days=settings.stale_valuation_days,
    )


@router.get("/settings", response_model=NotificationSettingsRead)
def get_notification_settings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Your notification choices. Every notification is off until you switch it on."""
    return _read(db, user, settings_of(db, user.id))


@router.put("/settings", response_model=NotificationSettingsRead)
def update_notification_settings(
    payload: NotificationSettingsBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if payload.weekly_summary_scope == Scope.HOUSEHOLD and membership_of(db, user.id) is None:
        raise HTTPException(status_code=422, detail="The household scope needs you to be in a household")
    settings = settings_of(db, user.id)
    for name, value in payload.model_dump().items():
        setattr(settings, name, value.value if isinstance(value, Scope) else value)
    db.add(settings)
    db.commit()
    return _read(db, user, settings)


class TestSent(BaseModel):
    channels: list[str] = Field(description="The channels the test went out on")


@router.post("/test", response_model=TestSent)
def send_test_notification(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """A sample with no figures through every channel, to check it works. Never counts as sent."""
    if not channels_for(db, user):
        raise HTTPException(status_code=409, detail="No channel can send notifications")
    return TestSent(channels=send_test(db, user))


class OutboxItem(BaseModel):
    id: int
    kind: str
    params: dict[str, Any] = Field(description="Never an amount: names, day counts, directions and percentages")
    created_at: datetime


class OutboxShown(BaseModel):
    ids: list[int]


@router.get("/outbox", response_model=list[OutboxItem])
def desktop_outbox(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The desktop app's notifications not shown yet, oldest first."""
    return [OutboxItem(id=i.id, kind=i.kind, params=i.params, created_at=i.created_at) for i in desktop.pending(db, user.id)]


@router.post("/outbox/shown", status_code=204)
def desktop_outbox_shown(payload: OutboxShown, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Marks the desktop app's notifications as shown, so they aren't shown again."""
    desktop.mark_shown(db, user.id, payload.ids)
    return Response(status_code=204)


# --- The e-mail address (design Decision 9) ---


class EmailAddress(BaseModel):
    email: str = Field(max_length=254, description="Where e-mail notifications go, once confirmed")
    language: Lang = Field(Lang.EN, description="The e-mails' language: the app's when the address is saved")

    @field_validator("email")
    @classmethod
    def _check_email(cls, value: str) -> str:
        value = value.strip()
        name, address = parseaddr(value)
        local, _, domain = address.rpartition("@")
        if name or address != value or not local or "." not in domain or any(c.isspace() for c in value):
            raise ValueError("Not an e-mail address")
        return value


class EmailCode(BaseModel):
    code: str = Field(pattern=r"^\d{6}$", description="The 6-digit code e-mailed to the address")


class EmailSaved(BaseModel):
    code_sent: bool = Field(description="False when only the language of a confirmed address changed")


@router.put("/email", response_model=EmailSaved)
@limiter.limit(auth_rate_limit)
def save_email_address(
    request: Request,
    payload: EmailAddress,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Saves your address. A new one (or one not confirmed yet) gets a 6-digit code to confirm it,
    and nothing else goes to it until then; a confirmed one only changes language."""
    sender = _email_sender()
    if sender is None:
        raise HTTPException(status_code=409, detail="This server can't send e-mail")
    try:
        sent = email.set_address(db, sender.config, user, payload.email, payload.language)
    except email.TooSoon:
        raise HTTPException(status_code=429, detail="A code was just sent: wait a minute before asking again") from None
    except email.CodeNotSent:
        raise HTTPException(status_code=502, detail="The code couldn't be sent: check the address, or ask your admin") from None
    return EmailSaved(code_sent=sent)


@router.post("/email/confirm", status_code=204)
@limiter.limit(auth_rate_limit)
def confirm_email_address(
    request: Request,
    payload: EmailCode,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Confirms your address with the code e-mailed to it. Detail: no_code, expired, wrong_code or
    too_many_attempts (the code is then wiped: ask for a new one)."""
    try:
        email.confirm_address(db, user, payload.code)
    except email.CodeRefused as refused:
        raise HTTPException(status_code=422, detail=refused.reason) from None
    return Response(status_code=204)


@router.delete("/email", status_code=204)
def remove_email_address(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Deletes your address: no more e-mail."""
    email.remove_address(db, user)
    return Response(status_code=204)
