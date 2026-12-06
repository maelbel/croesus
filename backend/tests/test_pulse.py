"""Pulse: what needs attention across the apps, computed from the data on every read."""

from datetime import date
from decimal import Decimal

import pytest

import app.modules.cashflow.routes.recurring as recurring_routes
import app.modules.cashflow.services.recurring as recurring_service
import app.modules.pulse.routes.pulse as pulse_routes
import app.platform.pulse as pulse_platform
from app.modules.cashflow.models import Import
from app.modules.wealth.models import Asset, AssetClass
from app.platform.pulse import (
    PulseItem,
    PulseLevel,
    pulse_items,
    register_pulse_provider,
)

TODAY = date(2026, 11, 4)


@pytest.fixture
def alice(api, monkeypatch):
    for module in (recurring_service, recurring_routes, pulse_routes):
        monkeypatch.setattr(module, "today", lambda: TODAY)
    user = api.create_user("alice")
    return api, user, api.act_as(user)


@pytest.fixture
def client(alice):
    return alice[2]


def _account(client, name="Compte courant", type_="checking") -> int:
    return client.post("/accounts", json={"name": name, "type": type_}).json()["id"]


def _tx(client, account: int, amount: str, label: str, day: date, **extra) -> dict:
    response = client.post(
        "/cashflow/transactions",
        json={"account_id": account, "date": day.isoformat(), "amount": amount, "label": label, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _value(client, account: int, value: str, day: date = date(2026, 11, 1)) -> None:
    assert client.post("/valuations", json={"account_id": account, "date": day.isoformat(), "value": value}).status_code == 201


def _items(client) -> dict[str, dict]:
    body = client.get("/pulse").json()
    assert body["today"] == TODAY.isoformat()
    return {item["id"]: item for item in body["items"]}


def _with_rent(client, balance: str) -> int:
    """A checking account with a confirmed 780.00 rent due on the 5th, and `balance` on the 1st."""
    account = _account(client)
    for month in (8, 9, 10):
        _tx(client, account, "-780.00", "PRLV SEPA LOYER", date(2026, month, 5))
    [rent] = client.post("/cashflow/recurring/detect").json()
    client.post(f"/cashflow/recurring/{rent['id']}/confirm")
    _value(client, account, balance)
    return account


class TestLowBalance:
    def test_alert_below_zero(self, client):
        account = _with_rent(client, "700.00")
        item = _items(client)[f"low_balance:{account}"]
        assert item["app"] == "cashflow"
        assert item["level"] == "alert"
        assert item["params"] == {
            "account_id": account, "account_name": "Compte courant", "currency": "EUR",
            "balance": "-80.00", "date": "2026-11-05", "buffer": "300.00",
        }

    def test_warning_below_the_buffer_and_the_buffer_is_a_setting(self, client):
        account = _with_rent(client, "1000.00")
        assert _items(client)[f"low_balance:{account}"]["level"] == "warning"  # 220.00 < 300.00

        assert client.put("/cashflow/settings", json={"low_balance_buffer": "200.00"}).json() == {"low_balance_buffer": "200.00"}
        assert f"low_balance:{account}" not in _items(client)

    def test_gone_once_the_balance_is_high_enough(self, client):
        account = _with_rent(client, "700.00")
        _value(client, account, "2000.00", date(2026, 11, 3))
        assert f"low_balance:{account}" not in _items(client)

    def test_settings_default_and_validation(self, client):
        assert client.get("/cashflow/settings").json() == {"low_balance_buffer": "300.00"}
        assert client.put("/cashflow/settings", json={"low_balance_buffer": "-1"}).status_code == 422


class TestCashflowHousekeeping:
    def test_uncategorized_transactions_until_categorized(self, client):
        account = _account(client)
        rows = [_tx(client, account, "-12.00", f"CB SHOP {i}", date(2026, 11, 2)) for i in range(3)]
        assert _items(client)["uncategorized"]["params"] == {"count": 3}

        category = client.get("/cashflow/categories").json()[0]["id"]
        client.post("/cashflow/transactions/categorize", json={"transaction_ids": [r["id"] for r in rows], "category_id": category})
        assert "uncategorized" not in _items(client)

    def test_transfers_between_own_accounts_need_no_category(self, client):
        checking = _account(client)
        savings = _account(client, "Livret A", "regulated_savings")
        _tx(client, checking, "-100.00", "VIR LIVRET A", date(2026, 11, 2))
        _tx(client, savings, "100.00", "VIR COMPTE COURANT", date(2026, 11, 2))
        assert "uncategorized" not in _items(client)

    def test_recurring_suggestions_waiting(self, client):
        account = _account(client)
        for month in (8, 9, 10):
            _tx(client, account, "-9.99", "PRLV MUSIQUE", date(2026, month, 2))
        [suggestion] = client.post("/cashflow/recurring/detect").json()
        assert _items(client)["recurring_suggestions"]["params"] == {"count": 1}

        client.post(f"/cashflow/recurring/{suggestion['id']}/dismiss")
        assert "recurring_suggestions" not in _items(client)

    def test_recent_price_increase(self, client):
        account = _account(client)
        for month in (8, 9, 10):
            _tx(client, account, "-13.49", "PRLV STREAMFLIX", date(2026, month, 2))
        [item] = client.post("/cashflow/recurring/detect").json()
        client.post(f"/cashflow/recurring/{item['id']}/confirm")
        _tx(client, account, "-14.99", "PRLV STREAMFLIX", date(2026, 11, 2))

        [increase] = [i for i in _items(client).values() if i["kind"] == "price_increase"]
        assert increase["level"] == "hint"
        assert increase["params"] | {"recurring_id": None, "payee_id": None} == {
            "recurring_id": None, "payee_id": None, "payee_name": "STREAMFLIX", "interval": "monthly",
            "previous_amount": "13.49", "amount": "14.99", "yearly_difference": "18.00",
            "date": "2026-11-02", "currency": "EUR",
        }

    def test_balance_mismatch_with_the_latest_file(self, alice):
        api, user, client = alice
        account = _account(client)
        _value(client, account, "1000.00")
        _tx(client, account, "-50.00", "CB SHOP", date(2026, 11, 2), category_id=client.get("/cashflow/categories").json()[0]["id"])
        with api.session_factory() as db:
            db.add(Import(
                user_id=user.id, account_id=account, file_name="nov.ofx", format="ofx", new_count=1,
                duplicate_count=0, rejected_count=0, balance=Decimal("971.50"), balance_date=date(2026, 11, 2),
            ))
            db.commit()

        item = _items(client)[f"balance_mismatch:{account}"]
        assert item["level"] == "warning"
        assert item["params"]["difference"] == "21.50"
        assert (item["params"]["file_balance"], item["params"]["ledger_balance"]) == ("971.50", "950.00")


class TestEnvelopes:
    @pytest.fixture
    def food(self, client):
        categories = {c["key"]: c["id"] for c in client.get("/cashflow/categories").json()}
        account = _account(client)
        envelope = client.post(
            "/envelopes", json={"name": "Restaurants", "target_amount": "150.00", "category_ids": [categories["food.restaurants"]]}
        ).json()
        return account, categories["food.restaurants"], envelope["id"]

    def test_overspent(self, client, food):
        account, category, envelope = food
        _tx(client, account, "-192.10", "CB CHEZ PAULETTE", date(2026, 11, 2), category_id=category)
        item = _items(client)[f"envelope_overspent:{envelope}"]
        assert (item["app"], item["level"]) == ("envelopes", "warning")
        assert item["params"]["over"] == "42.10"

    def test_nearly_spent(self, client, food):
        account, category, envelope = food
        _tx(client, account, "-140.00", "CB SUSHI", date(2026, 11, 2), category_id=category)
        item = _items(client)[f"envelope_nearly_spent:{envelope}"]
        assert (item["level"], item["params"]["left"]) == ("hint", "10.00")

    def test_quiet_with_room_left(self, client, food):
        account, category, _ = food
        _tx(client, account, "-20.00", "CB SUSHI", date(2026, 11, 2), category_id=category)
        assert not [i for i in _items(client).values() if i["app"] == "envelopes"]


class TestAccounts:
    def test_stale_valuation(self, client):
        account = _account(client, "Livret A", "regulated_savings")
        _value(client, account, "8000.00", date(2026, 9, 1))
        item = _items(client)[f"stale_valuation:{account}"]
        assert item["params"] == {
            "account_id": account, "account_name": "Livret A", "account_type": "regulated_savings",
            "last_date": "2026-09-01", "days": 64,
        }
        _value(client, account, "8010.00", date(2026, 11, 1))
        assert f"stale_valuation:{account}" not in _items(client)

    def test_unpriced_holdings(self, alice):
        api, user, client = alice
        account = _account(client, "PEA", "pea")
        with api.session_factory() as db:
            db.add_all([
                Asset(user_id=user.id, account_id=account, name="World ETF", symbol="CW8", asset_class=AssetClass.ETF,
                      quantity=Decimal(3), unit_cost=Decimal(400)),
                Asset(user_id=user.id, account_id=account, name="Private fund", asset_class=AssetClass.FUND,
                      quantity=Decimal(1), unit_cost=Decimal(1000)),
            ])
            db.commit()
        item = _items(client)[f"unpriced_holdings:{account}"]
        assert (item["level"], item["params"]["count"]) == ("warning", 1)


class TestFeed:
    def test_most_urgent_first(self, client):
        account = _with_rent(client, "700.00")
        _tx(client, account, "-12.00", "CB SHOP", date(2026, 11, 2))
        levels = [item["level"] for item in client.get("/pulse").json()["items"]]
        assert levels == sorted(levels, key=["alert", "warning", "hint"].index)
        assert levels[0] == "alert"

    def test_a_hidden_app_adds_nothing(self, client):
        account = _account(client)
        _tx(client, account, "-12.00", "CB SHOP", date(2026, 11, 2))
        client.patch("/apps/cashflow", json={"enabled": False})
        assert "uncategorized" not in _items(client)

    def test_items_are_per_user(self, alice):
        api, _, client = alice
        _tx(client, _account(client), "-12.00", "CB SHOP", date(2026, 11, 2))
        assert api.act_as(api.create_user("bob")).get("/pulse").json()["items"] == []

    def test_providers_register_once_and_rank_by_level(self, db_session, monkeypatch):
        monkeypatch.setattr(pulse_platform, "_providers", [])

        def provider(db, user_id, on):
            return [PulseItem("h", "h", PulseLevel.HINT), PulseItem("a", "a", PulseLevel.ALERT)]

        register_pulse_provider("test-app", provider)
        register_pulse_provider("test-app", provider)
        assert [(e.app, e.item.id) for e in pulse_items(db_session, 1, TODAY)] == [("test-app", "a"), ("test-app", "h")]
