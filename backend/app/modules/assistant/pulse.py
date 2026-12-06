"""What the Assistant adds to Pulse (see app/platform/pulse.py). Pulse is read often, so this
never calls the model: it only says last month's recap can be written, or is ready."""

from datetime import date

from sqlalchemy.orm import Session

from app.modules.assistant.models import MonthlyRecap
from app.modules.assistant.services.access import APP_ID
from app.modules.assistant.services.setup import settings_of
from app.modules.cashflow.services.stats import add_months, month_start, monthly_stats
from app.platform.pulse import PulseItem, PulseLevel, register_pulse_provider


def assistant_pulse(db: Session, user_id: int, on: date) -> list[PulseItem]:
    settings = settings_of(db, user_id)
    if settings is None or not (settings.write_recap and settings.read_transactions):
        return []
    month = add_months(month_start(on), -1)
    previous = monthly_stats(db, user_id, month, 1)[0]
    if not previous.income and not previous.spending:
        return []
    ready = (
        db.query(MonthlyRecap.id).filter(MonthlyRecap.user_id == user_id, MonthlyRecap.month == month).first()
        is not None
    )
    return [
        PulseItem(
            id=f"monthly_recap:{month.strftime('%Y-%m')}",
            kind="monthly_recap",
            level=PulseLevel.HINT,
            params={"month": month, "ready": int(ready)},
        )
    ]


def register_pulse() -> None:
    register_pulse_provider(APP_ID, assistant_pulse)
