"""In-process event dispatcher, so modules react to each other without importing each other.

Handlers run synchronously, in the order they subscribed, inside the database transaction of the
change that published the event: the same guarantee make_crud_router's after_write gives. They get
the publisher's session and must not commit; if one raises, the exception reaches the publisher
and nothing is committed. A handler belongs to an app, and is skipped for a user who has hidden
that app — except handlers subscribed with app_id=None, which keep data consistent (e.g. removing
an account's ledger) and always run.
"""

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.platform.apps import disabled_app_ids

TRANSACTIONS_IMPORTED = "transactions.imported"  # account_id, transaction_ids
TRANSACTION_CATEGORIZED = "transaction.categorized"  # transaction_id
VALUATION_RECORDED = "valuation.recorded"  # account_id; any change to an account's valuations
PRICES_REFRESHED = "prices.refreshed"  # no payload
ACCOUNT_DELETED = "account.deleted"  # account_id; published after the delete is flushed
LIABILITY_BALANCE_RECORDED = "liability.balance_recorded"  # liability_id; any manual balance change

EVENTS = frozenset(
    {
        TRANSACTIONS_IMPORTED,
        TRANSACTION_CATEGORIZED,
        VALUATION_RECORDED,
        PRICES_REFRESHED,
        ACCOUNT_DELETED,
        LIABILITY_BALANCE_RECORDED,
    }
)

type Handler = Callable[..., None]
"""Called as handler(db, user_id=..., **payload). user_id is None for an event that isn't about
one owner, like the background price refresh covering every owner."""


@dataclass(frozen=True)
class _Subscription:
    event: str
    handler: Handler
    app_id: str | None


_subscriptions: list[_Subscription] = []


def _check_event(event: str) -> None:
    if event not in EVENTS:
        raise ValueError(f"Unknown event {event!r}")


def subscribe(event: str, handler: Handler, *, app_id: str | None) -> None:
    _check_event(event)
    _subscriptions.append(_Subscription(event, handler, app_id))


def publish(db: Session, event: str, *, user_id: int | None, **payload) -> None:
    _check_event(event)
    subscriptions = [s for s in _subscriptions if s.event == event]
    if not subscriptions:
        return
    hidden = disabled_app_ids(db, user_id) if user_id is not None else set()
    for subscription in subscriptions:
        if subscription.app_id is None or subscription.app_id not in hidden:
            subscription.handler(db, user_id=user_id, **payload)
