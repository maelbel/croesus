"""The desktop channel (#178): notifications the desktop app shows as system notifications.

The backend can't show anything on the desktop: it runs as the app's sidecar, a separate process.
So sending a notification puts it in an outbox, and the app reads the outbox when it starts and
every few minutes, shows each item in the user's language, and marks it shown. An item the app
hasn't shown yet (closed, or the system blocking notifications) waits for the next read, for a while.

A desktop notification is entirely on screen, so an outbox item holds no amount at all: names, day
counts, and for the weekly summary the direction and percentage of the change (design §5).
Registered only by the desktop sidecar (desktop_main.py), never on a self-hosted server.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.database import Base
from app.core.ownership import Owned
from app.core.users import User
from app.platform.notifications import Headline, Notification, NotificationKind

CHANNEL = "desktop"
UNSHOWN_KEPT_FOR = timedelta(days=7)  # older news isn't worth a notification any more
SHOWN_KEPT_FOR = timedelta(days=30)


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class NotificationOutbox(Owned, Base):
    __tablename__ = "notification_outbox"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    params: Mapped[dict[str, Any]] = mapped_column(JSON)  # never an amount, see desktop_params
    created_at: Mapped[datetime] = mapped_column(DateTime)
    shown_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)


def _percent(change: Decimal, base: Decimal) -> str | None:
    """The change as a percentage of where it started, to one decimal; None when that's
    meaningless (it started at zero or below)."""
    if base <= 0:
        return None
    return str((change / base * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _direction(change: Decimal) -> str:
    return "up" if change > 0 else "down" if change < 0 else "flat"


def desktop_params(notification: Notification) -> dict[str, Any]:
    """What the desktop app needs to word a notification, with every amount left out."""
    params = notification.params
    match notification.kind:
        case NotificationKind.WEEKLY_SUMMARY:
            net_worth = params["net_worth"]
            return {
                "scope": params["scope"],
                "week_direction": _direction(params["week_change"]),
                "week_percent": _percent(params["week_change"], net_worth - params["week_change"]),
                "month_direction": _direction(params["month_change"]),
                "month_percent": _percent(params["month_change"], net_worth - params["month_change"]),
            }
        case NotificationKind.ENVELOPE_OVERSPENT:
            return {"envelope_id": params["envelope_id"], "envelope_name": params["envelope_name"]}
        case NotificationKind.STALE_VALUATION:
            return {"account_id": params["account_id"], "account_name": params["account_name"],
                    "threshold": params["threshold"]}
        case _:
            return {}


@dataclass(frozen=True)
class DesktopSender:
    channel: str = CHANNEL

    def available_for(self, db: Session, user: User) -> bool:
        return True

    def send(self, db: Session, user: User, notification: Notification, headline: Headline) -> None:
        db.add(NotificationOutbox(user_id=user.id, kind=notification.kind.value, params=desktop_params(notification),
                                  created_at=utcnow()))


def pending(db: Session, user_id: int) -> list[NotificationOutbox]:
    """The user's items not shown yet, oldest first. Prunes what's too old to keep first."""
    now = utcnow()
    mine = db.query(NotificationOutbox).filter(NotificationOutbox.user_id == user_id)
    mine.filter(NotificationOutbox.shown_at.is_(None), NotificationOutbox.created_at < now - UNSHOWN_KEPT_FOR).delete()
    mine.filter(NotificationOutbox.shown_at.isnot(None), NotificationOutbox.shown_at < now - SHOWN_KEPT_FOR).delete()
    db.commit()
    return mine.filter(NotificationOutbox.shown_at.is_(None)).order_by(NotificationOutbox.id).all()


def mark_shown(db: Session, user_id: int, ids: list[int]) -> None:
    """Another user's ids are ignored, as are ids already shown."""
    (
        db.query(NotificationOutbox)
        .filter(NotificationOutbox.user_id == user_id, NotificationOutbox.id.in_(ids),
                NotificationOutbox.shown_at.is_(None))
        .update({NotificationOutbox.shown_at: utcnow()}, synchronize_session=False)
    )
    db.commit()
