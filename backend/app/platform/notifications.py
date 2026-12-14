"""Notifications: what Croesus tells you when the app is closed (#178, docs/design/notifications.md).

Each app registers a rule per kind of notification (a function of the database, the user's
notification settings and today) that returns what there is to say. Most rules reuse that app's
Pulse detection: a notification is a Pulse observation worth sending, once.

Every kind is off until the user switches it on (NotificationSettings, one row per user, created
with everything off). A run sends what's new through every registered sender and records it in
NotificationLog, so the same thing is never sent twice on a channel: the key of a notification says
what it's about and when it may be sent again (a week, a month, a valuation date...).

A notification carries a `kind` and `params`, like a Pulse item. Its headline (title and preview)
never holds an amount: that's what a lock screen or a mail client's list shows. Amounts only go
in the body, which the sender builds from `params`.
"""

import enum
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Protocol

from sqlalchemy import Boolean, DateTime, Integer, String, UniqueConstraint, or_
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.database import Base
from app.core.household import Scope, membership_of
from app.core.ownership import Owned
from app.core.users import User
from app.platform.apps import disabled_app_ids

logger = logging.getLogger(__name__)


class NotificationKind(enum.StrEnum):
    WEEKLY_SUMMARY = "weekly_summary"
    ENVELOPE_OVERSPENT = "envelope_overspent"
    STALE_VALUATION = "stale_valuation"
    TEST = "test"  # "Send a test" in Settings: no rule, never logged


STALE_THRESHOLDS = (30, 60, 90)
LOG_KEPT_FOR = timedelta(days=365)


class NotificationSettings(Owned, Base):
    """A user's notification choices. No row means every notification is off."""

    __tablename__ = "notification_settings"
    __table_args__ = (UniqueConstraint("user_id", name="uq_notification_settings_user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    weekly_summary_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    weekly_summary_day: Mapped[int] = mapped_column(Integer, default=0)  # 0 = Monday
    weekly_summary_hour: Mapped[int] = mapped_column(Integer, default=8)
    # The server can't see the Mine / Household switch (it's kept by the browser), so the summary
    # has its own (design §4). Read through summary_scope, which falls back to mine.
    weekly_summary_scope: Mapped[str] = mapped_column(String(10), default=Scope.MINE.value)
    envelope_overspent_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    stale_valuation_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    stale_valuation_days: Mapped[int] = mapped_column(Integer, default=60)
    # The e-mail channel (design Decisions 9 and 10): nothing is sent to the address until it's
    # confirmed with the code sent to it. The code is stored hashed, and wiped once used.
    email: Mapped[str | None] = mapped_column(String(254), default=None)
    email_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    email_language: Mapped[str] = mapped_column(String(5), default="en")
    email_code_hash: Mapped[str | None] = mapped_column(String(255), default=None)
    email_code_expires_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    email_code_attempts: Mapped[int] = mapped_column(Integer, default=0)


class NotificationLog(Owned, Base):
    """What was sent, on which channel. Holds no amount."""

    __tablename__ = "notification_log"
    __table_args__ = (UniqueConstraint("user_id", "key", "channel", name="uq_notification_log_user_key_channel"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    key: Mapped[str] = mapped_column(String(100))
    channel: Mapped[str] = mapped_column(String(20))
    sent_at: Mapped[datetime] = mapped_column(DateTime)


def default_settings(user_id: int) -> NotificationSettings:
    """A user's settings before they change anything: every notification off. Not added to the
    session."""
    return NotificationSettings(
        user_id=user_id,
        weekly_summary_enabled=False,
        weekly_summary_day=0,
        weekly_summary_hour=8,
        weekly_summary_scope=Scope.MINE.value,
        envelope_overspent_enabled=False,
        stale_valuation_enabled=False,
        stale_valuation_days=60,
        email=None,
        email_confirmed_at=None,
        email_language="en",
        email_code_hash=None,
        email_code_expires_at=None,
        email_code_attempts=0,
    )


def settings_of(db: Session, user_id: int) -> NotificationSettings:
    row = db.query(NotificationSettings).filter(NotificationSettings.user_id == user_id).one_or_none()
    return row or default_settings(user_id)


def summary_scope(db: Session, settings: NotificationSettings) -> Scope:
    """The weekly summary's scope: household only while the user is still in one."""
    if settings.weekly_summary_scope == Scope.HOUSEHOLD and membership_of(db, settings.user_id) is not None:
        return Scope.HOUSEHOLD
    return Scope.MINE


# --- Rules ---


@dataclass(frozen=True)
class Notification:
    key: str  # what it's about and when it may be sent again, e.g. "envelope_overspent:12:2026-12"
    kind: NotificationKind
    params: dict[str, Any] = field(default_factory=dict)


type NotificationRule = Callable[[Session, NotificationSettings, date], list[Notification]]


@dataclass(frozen=True)
class _Rule:
    app_id: str
    kind: NotificationKind
    rule: NotificationRule


_rules: list[_Rule] = []


def register_notification_rule(app_id: str, kind: NotificationKind, rule: NotificationRule) -> None:
    if any(r.kind == kind for r in _rules):
        if any(r.kind == kind and r.rule is rule for r in _rules):
            return
        raise ValueError(f"A rule for {kind!r} is already registered")
    _rules.append(_Rule(app_id, kind, rule))


def weekly_slot(settings: NotificationSettings, now: datetime) -> datetime:
    """This ISO week's chosen day and hour."""
    monday = now.date() - timedelta(days=now.weekday())
    return datetime.combine(monday + timedelta(days=settings.weekly_summary_day), time(settings.weekly_summary_hour))


def week_key(on: date) -> str:
    year, week, _ = on.isocalendar()
    return f"{year}-W{week:02d}"


def _is_on(settings: NotificationSettings, kind: NotificationKind, now: datetime) -> bool:
    match kind:
        case NotificationKind.WEEKLY_SUMMARY:
            # Due from the chosen slot to the end of the week, so a run missed at that hour (the
            # server down, the desktop app closed) still sends it that week, once.
            return settings.weekly_summary_enabled and now >= weekly_slot(settings, now)
        case NotificationKind.ENVELOPE_OVERSPENT:
            return settings.envelope_overspent_enabled
        case NotificationKind.STALE_VALUATION:
            return settings.stale_valuation_enabled
        case _:
            return False


def due_notifications(db: Session, settings: NotificationSettings, now: datetime) -> list[Notification]:
    """What the user's switched-on rules say now, sent or not. Rules of apps the user hid don't run."""
    hidden = disabled_app_ids(db, settings.user_id)
    return [
        notification
        for registration in _rules
        if registration.app_id not in hidden and _is_on(settings, registration.kind, now)
        for notification in registration.rule(db, settings, now.date())
    ]


# --- Headlines: what a lock screen or a mail client's list shows. Never an amount. ---


@dataclass(frozen=True)
class Headline:
    title: str
    preview: str


def headline(notification: Notification) -> Headline:
    params = notification.params
    match notification.kind:
        case NotificationKind.WEEKLY_SUMMARY:
            return Headline("Your weekly summary", "How your net worth moved this week.")
        case NotificationKind.ENVELOPE_OVERSPENT:
            return Headline(
                f"An envelope is overspent: {params['envelope_name']}",
                "This month's spending is over its target.",
            )
        case NotificationKind.STALE_VALUATION:
            return Headline(
                f"{params['account_name']} hasn't been valued for {params['threshold']} days",
                "Record its current value to keep your net worth up to date.",
            )
        case NotificationKind.TEST:
            return Headline("Croesus notifications work", "This is a test: nothing needs your attention.")


# --- Sending ---


class Sender(Protocol):
    """A channel. `available_for` says whether it can reach a user (e-mail: once their address is
    confirmed); when it can't, nothing is sent or logged, so it all goes out once it can. `send`
    raises when the notification didn't go out; it's then retried at the next run. It may add rows
    to `db`: they're committed with the log entry, or not at all."""

    channel: str

    def available_for(self, db: Session, user: User) -> bool: ...

    def send(self, db: Session, user: User, notification: Notification, headline: Headline) -> None: ...


_senders: list[Sender] = []


def register_sender(sender: Sender) -> None:
    if sender not in _senders:
        _senders.append(sender)


def registered_senders() -> list[Sender]:
    return list(_senders)


def channels_for(db: Session, user: User) -> list[str]:
    """The channels that can reach this user now."""
    return [sender.channel for sender in registered_senders() if sender.available_for(db, user)]


@dataclass(frozen=True)
class Sent:
    user_id: int
    key: str
    channel: str


def _already_sent(db: Session, user_id: int, channel: str) -> set[str]:
    rows = db.query(NotificationLog.key).filter(NotificationLog.user_id == user_id, NotificationLog.channel == channel)
    return {key for (key,) in rows}


def run_notifications(db: Session, now: datetime, senders: list[Sender] | None = None) -> list[Sent]:
    """Sends what's new to every user with a notification switched on, through every sender, and
    records it. `now` is the instance's local time (the weekly slot is in it). Returns what was sent."""
    senders = registered_senders() if senders is None else senders
    db.query(NotificationLog).filter(NotificationLog.sent_at < now - LOG_KEPT_FOR).delete()
    db.commit()
    if not senders:
        return []

    users_on = (
        db.query(NotificationSettings)
        .filter(or_(
            NotificationSettings.weekly_summary_enabled.is_(True),
            NotificationSettings.envelope_overspent_enabled.is_(True),
            NotificationSettings.stale_valuation_enabled.is_(True),
        ))
        .order_by(NotificationSettings.user_id)
        .all()
    )
    sent: list[Sent] = []
    for settings in users_on:
        user = db.get(User, settings.user_id)
        notifications = due_notifications(db, settings, now)
        for sender in senders:
            if not sender.available_for(db, user):
                continue
            done = _already_sent(db, settings.user_id, sender.channel)
            for notification in notifications:
                if notification.key in done:
                    continue
                try:
                    sender.send(db, user, notification, headline(notification))
                except Exception:
                    db.rollback()
                    # The key holds ids and dates only, never an amount.
                    logger.warning("Notification %s for user %s failed on %s; retried at the next run",
                                   notification.key, settings.user_id, sender.channel, exc_info=True)
                    continue
                db.add(NotificationLog(user_id=settings.user_id, kind=notification.kind.value, key=notification.key,
                                       channel=sender.channel, sent_at=now))
                db.commit()
                sent.append(Sent(settings.user_id, notification.key, sender.channel))
    return sent


TEST_NOTIFICATION = Notification("test", NotificationKind.TEST)


def send_test(db: Session, user: User) -> list[str]:
    """A sample, with no figures, through every channel, to check it works. Never logged, so it can
    be sent again at once. Returns the channels it went out on."""
    channels = []
    for sender in registered_senders():
        if not sender.available_for(db, user):
            continue
        try:
            sender.send(db, user, TEST_NOTIFICATION, headline(TEST_NOTIFICATION))
        except Exception:
            db.rollback()
            logger.warning("Test notification for user %s failed on %s", user.id, sender.channel, exc_info=True)
            continue
        db.commit()
        channels.append(sender.channel)
    return channels
