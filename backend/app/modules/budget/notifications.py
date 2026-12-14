"""What the envelopes app sends as notifications (see app/platform/notifications.py)."""

from datetime import date

from sqlalchemy.orm import Session

from app.modules.budget.pulse import APP_ID, envelopes_pulse
from app.platform.notifications import (
    Notification,
    NotificationKind,
    NotificationSettings,
    register_notification_rule,
)


def overspent_envelopes(db: Session, settings: NotificationSettings, on: date) -> list[Notification]:
    """Pulse's overspent envelopes, once per envelope and month. Envelopes are never shared, so
    these are always the user's own."""
    return [
        Notification(f"envelope_overspent:{item.params['envelope_id']}:{on:%Y-%m}",
                     NotificationKind.ENVELOPE_OVERSPENT, dict(item.params))
        for item in envelopes_pulse(db, settings.user_id, on)
        if item.kind == "envelope_overspent"
    ]


def register_notifications() -> None:
    register_notification_rule(APP_ID, NotificationKind.ENVELOPE_OVERSPENT, overspent_envelopes)
