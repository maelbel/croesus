from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.household import Scope, membership_of
from app.core.users import User
from app.platform.notifications import (
    NotificationSettings,
    registered_senders,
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
        description="The channels that can send. Empty: nothing is sent yet, but the choices are kept"
    )


def _read(db: Session, settings: NotificationSettings) -> NotificationSettingsRead:
    return NotificationSettingsRead(
        channels=[sender.channel for sender in registered_senders()],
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
    return _read(db, settings_of(db, user.id))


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
    return _read(db, settings)
