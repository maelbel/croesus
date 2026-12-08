"""What the Insights app adds to Pulse (see app/platform/pulse.py)."""

from datetime import date

from sqlalchemy.orm import Session

from app.modules.insights.models import InsightsSettings
from app.modules.insights.service import NEAR_CEILING, ceilings
from app.modules.insights.wrappers import wrapper_statuses
from app.platform.pulse import PulseItem, PulseLevel, register_pulse_provider

APP_ID = "insights"


def insights_pulse(db: Session, user_id: int, on: date) -> list[PulseItem]:
    """A tax wrapper whose deposits reached its ceiling, or are within 5% of it; and a wrapper you
    said you're eligible for that you haven't opened, or left empty."""
    items = []
    for c in ceilings(db, user_id):
        if c.ratio < NEAR_CEILING:
            continue
        kind = "ceiling_reached" if c.left == 0 else "ceiling_near"
        items.append(PulseItem(
            f"{kind}:{c.account.id}", kind, PulseLevel.WARNING,
            {"account_id": c.account.id, "account_name": c.account.name, "account_type": c.account.type.value,
             "used": c.used, "ceiling": c.ceiling, "left": c.left, "currency": c.account.currency.value},
        ))
    # A wrapper you said you're eligible for (today, only the LEP asks), not opened or left empty.
    settings = db.query(InsightsSettings).filter(InsightsSettings.user_id == user_id).first()
    for w in wrapper_statuses(db, user_id, settings):
        if w.eligible and w.status != "opened" and not w.hidden:
            items.append(PulseItem(
                f"wrapper_unused:{w.wrapper.key}", "wrapper_unused", PulseLevel.HINT,
                {"wrapper": w.wrapper.key, "status": w.status, "ceiling": w.wrapper.ceiling},
            ))
    return items


def register_pulse() -> None:
    register_pulse_provider(APP_ID, insights_pulse)
