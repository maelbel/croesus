from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.users import User
from app.platform.pulse import PulseLevel, PulseParam, pulse_items

router = APIRouter(prefix="/pulse", tags=["pulse"])


def today() -> date:
    return datetime.now(UTC).date()


class PulseItemRead(BaseModel):
    id: str = Field(description="Stable while the item lasts, e.g. low_balance:3")
    app: str = Field(description="The app it comes from, where it's resolved")
    kind: str
    level: PulseLevel
    params: dict[str, str | int | None] = Field(
        description="What the item is about; amounts as decimal strings, dates as YYYY-MM-DD"
    )


class PulseRead(BaseModel):
    today: date
    items: list[PulseItemRead] = Field(description="Most urgent first")


def _param(value: PulseParam) -> str | int | None:
    if isinstance(value, Decimal):
        return str(value.quantize(Decimal("0.01")))
    if isinstance(value, date):
        return value.isoformat()
    return value


@router.get("", response_model=PulseRead)
def get_pulse(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """What needs attention across the visible apps. Observations from the data, never advice:
    each item goes away once its cause is resolved."""
    on = today()
    return PulseRead(
        today=on,
        items=[
            PulseItemRead(
                id=entry.item.id,
                app=entry.app,
                kind=entry.item.kind,
                level=entry.item.level,
                params={key: _param(value) for key, value in entry.item.params.items()},
            )
            for entry in pulse_items(db, user.id, on)
        ],
    )
