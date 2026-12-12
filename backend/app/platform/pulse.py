"""Pulse: one ranked feed of what needs attention, built from every app.

Each app registers a provider (a function of the database, the user and today) that returns its
items. Items are observations computed from the data on every read, never stored: one disappears
as soon as its cause is gone (a transaction categorized, a valuation recorded...). Providers of an
app the user has hidden aren't called.

An item carries a `kind` and `params` rather than text, so the frontend words it in the user's
language and links it to the page where it's resolved.
"""

import enum
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.platform.apps import disabled_app_ids


class PulseLevel(str, enum.Enum):
    ALERT = "alert"  # money is about to go wrong
    WARNING = "warning"  # something is off and worth checking
    HINT = "hint"  # housekeeping


LEVEL_ORDER = {PulseLevel.ALERT: 0, PulseLevel.WARNING: 1, PulseLevel.HINT: 2}

type PulseParam = str | int | Decimal | date | None


@dataclass(frozen=True)
class PulseItem:
    id: str  # stable across reads, e.g. "low_balance:3"
    kind: str
    level: PulseLevel
    params: dict[str, PulseParam] = field(default_factory=dict)


type PulseProvider = Callable[[Session, int, date], list[PulseItem]]


@dataclass(frozen=True)
class _Registration:
    app_id: str
    provider: PulseProvider


_providers: list[_Registration] = []


def register_pulse_provider(app_id: str, provider: PulseProvider) -> None:
    if any(r.app_id == app_id and r.provider is provider for r in _providers):
        return
    _providers.append(_Registration(app_id, provider))


@dataclass(frozen=True)
class AppPulseItem:
    app: str
    item: PulseItem


def pulse_items(db: Session, user_id: int, on: date, apps: set[str] | None = None) -> list[AppPulseItem]:
    """Every visible app's items (or only those of `apps`), most urgent first; within a level,
    apps keep their registration order and each app its own order."""
    hidden = disabled_app_ids(db, user_id)
    items = [
        AppPulseItem(registration.app_id, item)
        for registration in _providers
        if registration.app_id not in hidden and (apps is None or registration.app_id in apps)
        for item in registration.provider(db, user_id, on)
    ]
    return sorted(items, key=lambda entry: LEVEL_ORDER[entry.item.level])
