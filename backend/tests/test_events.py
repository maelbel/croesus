"""The in-process event dispatcher: ordering, transactional behaviour, hidden apps, publishers."""

from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.modules.budget.models import Envelope
from app.platform import events
from app.platform.apps import set_app_enabled
from app.platform.events import PRICES_REFRESHED, VALUATION_RECORDED, publish, subscribe

OWNER_ID = 1  # created by the db_session fixture


@pytest.fixture(autouse=True)
def isolated_subscriptions(monkeypatch):
    monkeypatch.setattr(events, "_subscriptions", [])


def test_handlers_run_in_subscription_order_with_the_payload(db_session):
    calls = []
    subscribe(VALUATION_RECORDED, lambda db, **kw: calls.append(("first", kw)), app_id="dashboard")
    subscribe(VALUATION_RECORDED, lambda db, **kw: calls.append(("second", kw)), app_id="envelopes")
    subscribe(PRICES_REFRESHED, lambda db, **kw: calls.append(("other event", kw)), app_id="dashboard")

    publish(db_session, VALUATION_RECORDED, user_id=OWNER_ID, account_id=5)

    assert calls == [
        ("first", {"user_id": OWNER_ID, "account_id": 5}),
        ("second", {"user_id": OWNER_ID, "account_id": 5}),
    ]


def test_handlers_share_the_publishers_transaction(db_session: Session):
    def write(db, **_):
        db.add(Envelope(user_id=OWNER_ID, name="from handler"))

    subscribe(VALUATION_RECORDED, write, app_id="envelopes")
    publish(db_session, VALUATION_RECORDED, user_id=OWNER_ID, account_id=1)
    db_session.rollback()

    assert db_session.query(Envelope).count() == 0


def test_a_failing_handler_stops_the_chain_and_reaches_the_publisher(db_session):
    calls = []

    def fail(db, **_):
        raise RuntimeError("handler failed")

    subscribe(VALUATION_RECORDED, fail, app_id="dashboard")
    subscribe(VALUATION_RECORDED, lambda db, **_: calls.append("after"), app_id="dashboard")

    with pytest.raises(RuntimeError, match="handler failed"):
        publish(db_session, VALUATION_RECORDED, user_id=OWNER_ID, account_id=1)
    assert calls == []


def test_handlers_of_an_app_the_user_hid_are_skipped(db_session):
    calls = []
    subscribe(VALUATION_RECORDED, lambda db, **_: calls.append("envelopes"), app_id="envelopes")
    subscribe(VALUATION_RECORDED, lambda db, **_: calls.append("dashboard"), app_id="dashboard")
    set_app_enabled(db_session, OWNER_ID, "envelopes", False)

    publish(db_session, VALUATION_RECORDED, user_id=OWNER_ID, account_id=1)

    assert calls == ["dashboard"]


def test_an_event_for_every_owner_runs_every_handler(db_session):
    calls = []
    subscribe(PRICES_REFRESHED, lambda db, **kw: calls.append(kw), app_id="envelopes")
    set_app_enabled(db_session, OWNER_ID, "envelopes", False)

    publish(db_session, PRICES_REFRESHED, user_id=None)

    assert calls == [{"user_id": None}]


def test_unknown_events_fail_fast(db_session):
    with pytest.raises(ValueError):
        subscribe("valuation.recordd", lambda db, **_: None, app_id="dashboard")
    with pytest.raises(ValueError):
        publish(db_session, "valuation.recordd", user_id=OWNER_ID)


def _create_account(client) -> int:
    return client.post("/accounts", json={"name": "Brokerage", "type": "brokerage"}).json()["id"]


def test_recording_a_valuation_publishes_and_a_failing_handler_rolls_it_back(api):
    received = []
    subscribe(VALUATION_RECORDED, lambda db, **kw: received.append(kw), app_id="dashboard")
    user = api.create_user("alice")
    client = api.act_as(user)
    account_id = _create_account(client)

    client.post("/valuations", json={"account_id": account_id, "date": "2026-01-01", "value": "10"})
    assert received == [{"user_id": user.id, "account_id": account_id}]

    def fail(db, **_):
        raise RuntimeError("handler failed")

    subscribe(VALUATION_RECORDED, fail, app_id="dashboard")
    with pytest.raises(RuntimeError):
        client.post("/valuations", json={"account_id": account_id, "date": "2026-01-02", "value": "20"})

    assert [v["value"] for v in client.get("/valuations").json()] == ["10.00"]


def test_asset_changes_and_price_refresh_publish(api, monkeypatch):
    from app.modules.wealth.services import pricing

    monkeypatch.setattr(pricing, "_cache_lookup", lambda *args, **kwargs: None)
    monkeypatch.setattr(pricing, "fetch_stock_price", lambda client, symbol: Decimal(12))
    received = []
    subscribe(VALUATION_RECORDED, lambda db, **kw: received.append((VALUATION_RECORDED, kw)), app_id="dashboard")
    subscribe(PRICES_REFRESHED, lambda db, **kw: received.append((PRICES_REFRESHED, kw)), app_id="dashboard")
    user = api.create_user("alice")
    client = api.act_as(user)
    account_id = _create_account(client)

    client.post(
        "/assets",
        json={"account_id": account_id, "name": "ETF", "symbol": "ETF", "asset_class": "etf", "quantity": "1", "unit_cost": "10"},
    )
    assert received == [(VALUATION_RECORDED, {"user_id": user.id, "account_id": account_id})]

    received.clear()
    client.post("/assets/refresh-prices")
    assert received == [
        (VALUATION_RECORDED, {"user_id": user.id, "account_id": account_id}),
        (PRICES_REFRESHED, {"user_id": user.id}),
    ]


def test_handlers_without_an_app_always_run(db_session):
    calls = []
    subscribe(VALUATION_RECORDED, lambda db, **_: calls.append("integrity"), app_id=None)
    set_app_enabled(db_session, OWNER_ID, "envelopes", False)

    publish(db_session, VALUATION_RECORDED, user_id=OWNER_ID, account_id=1)

    assert calls == ["integrity"]
