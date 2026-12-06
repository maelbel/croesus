"""What the envelopes app adds to Pulse (see app/platform/pulse.py)."""

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.budget.models import Envelope
from app.modules.budget.services.linked_envelopes import envelope_views
from app.platform.pulse import PulseItem, PulseLevel, register_pulse_provider

APP_ID = "envelopes"
NEARLY_SPENT = Decimal("0.9")


def envelopes_pulse(db: Session, user_id: int, on: date) -> list[PulseItem]:
    """Envelopes filled by categories that are overspent this month (warning) or 90% spent
    (hint). Envelopes kept by hand have no spending to compare with."""
    envelopes = db.query(Envelope).filter(Envelope.user_id == user_id).order_by(Envelope.name).all()
    currency = get_settings().reference_currency
    items = []
    for view in envelope_views(db, user_id, envelopes, on):
        target = view.envelope.target_amount
        if not view.linked or not target:
            continue
        spent = view.spent_this_month
        params = {"envelope_id": view.envelope.id, "envelope_name": view.envelope.name, "spent": spent,
                  "target": target, "currency": currency}
        if spent > target:
            items.append(PulseItem(f"envelope_overspent:{view.envelope.id}", "envelope_overspent", PulseLevel.WARNING,
                                   {**params, "over": spent - target}))
        elif spent >= target * NEARLY_SPENT:
            items.append(PulseItem(f"envelope_nearly_spent:{view.envelope.id}", "envelope_nearly_spent", PulseLevel.HINT,
                                   {**params, "left": target - spent}))
    return items


def register_pulse() -> None:
    register_pulse_provider(APP_ID, envelopes_pulse)
