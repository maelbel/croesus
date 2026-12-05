"""Two owners on one instance can't read, edit or delete each other's rows through any endpoint.

Another owner's row must look exactly like a missing one: 404 on get/update/delete, absent
from lists, and unusable as a reference (e.g. a valuation on someone else's account).
"""

from dataclasses import dataclass
from decimal import Decimal

import pytest

from app.modules.wealth.services import pricing


@dataclass
class CrudCase:
    path: str
    entity: str
    create: dict
    update: dict
    needs_account: bool = False
    has_get_by_id: bool = False


CRUD_CASES = [
    CrudCase("/accounts", "Account", {"name": "Checking", "type": "checking"}, {"name": "Renamed"}, has_get_by_id=True),
    CrudCase(
        "/valuations",
        "Valuation",
        {"date": "2026-01-01", "value": "100.00"},
        {"value": "200.00"},
        needs_account=True,
    ),
    CrudCase(
        "/assets",
        "Asset",
        {"name": "Cash", "asset_class": "other", "quantity": "1", "unit_cost": "10"},
        {"quantity": "2"},
        needs_account=True,
    ),
    CrudCase(
        "/liabilities",
        "Liability",
        {"name": "Loan", "type": "other", "initial_amount": "1000", "remaining_amount": "500"},
        {"remaining_amount": "400"},
    ),
    CrudCase("/envelopes", "Envelope", {"name": "Groceries"}, {"name": "Food"}),
]


def _create_account(client, name="Checking") -> int:
    response = client.post("/accounts", json={"name": name, "type": "checking"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _create(client, case: CrudCase) -> int:
    payload = dict(case.create)
    if case.needs_account:
        payload["account_id"] = _create_account(client)
    response = client.post(case.path, json=payload)
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.fixture
def owners(api):
    return api, api.create_user("alice"), api.create_user("bob")


@pytest.mark.parametrize("case", CRUD_CASES, ids=lambda c: c.path)
def test_other_owner_cannot_list_get_update_or_delete(owners, case):
    api, alice, bob = owners
    alice_id = _create(api.act_as(alice), case)

    client = api.act_as(bob)
    assert [item["id"] for item in client.get(case.path).json()] == []
    if case.has_get_by_id:
        assert client.get(f"{case.path}/{alice_id}").status_code == 404
    response = client.patch(f"{case.path}/{alice_id}", json=case.update)
    assert response.status_code == 404
    assert response.json() == {"detail": f"{case.entity} not found"}
    assert client.delete(f"{case.path}/{alice_id}").status_code == 404

    # Alice's row is untouched and still hers.
    client = api.act_as(alice)
    assert [item["id"] for item in client.get(case.path).json()] == [alice_id]
    assert client.patch(f"{case.path}/{alice_id}", json=case.update).status_code == 200
    assert client.delete(f"{case.path}/{alice_id}").status_code == 204


@pytest.mark.parametrize("case", [c for c in CRUD_CASES if c.needs_account], ids=lambda c: c.path)
def test_cannot_attach_rows_to_another_owners_account(owners, case):
    api, alice, bob = owners
    alice_account = _create_account(api.act_as(alice))

    response = api.act_as(bob).post(case.path, json={**case.create, "account_id": alice_account})
    assert response.status_code == 404
    assert response.json() == {"detail": "Account not found"}


def test_account_filter_does_not_reveal_other_owners_rows(owners):
    api, alice, bob = owners
    client = api.act_as(alice)
    alice_account = _create_account(client)
    client.post("/valuations", json={"account_id": alice_account, "date": "2026-01-01", "value": "1"})

    assert api.act_as(bob).get("/valuations", params={"account_id": alice_account}).json() == []


def test_net_worth_only_counts_own_rows(owners):
    api, alice, bob = owners
    client = api.act_as(alice)
    account = _create_account(client)
    client.post("/valuations", json={"account_id": account, "date": "2026-01-01", "value": "1000"})
    client.post("/liabilities", json={"name": "Loan", "type": "other", "initial_amount": "300", "remaining_amount": "300"})

    alice_net_worth = client.get("/dashboard/net-worth", params={"currency": "EUR"}).json()
    assert Decimal(alice_net_worth["net_worth"]) == Decimal(700)

    client = api.act_as(bob)
    bob_net_worth = client.get("/dashboard/net-worth", params={"currency": "EUR"}).json()
    assert Decimal(bob_net_worth["total_assets"]) == 0
    assert Decimal(bob_net_worth["total_liabilities"]) == 0
    assert client.get("/dashboard/net-worth/history", params={"currency": "EUR"}).json() == []


def test_each_owner_has_their_own_dashboard_layout(owners):
    api, alice, bob = owners
    client = api.act_as(alice)
    default_widgets = client.get("/dashboard/layout").json()["widgets"]
    assert default_widgets

    custom = [{"id": "list:accounts", "type": "list", "source": "accounts", "x": 0, "y": 0, "w": 12, "h": 3}]
    assert client.patch("/dashboard/layout", json={"widgets": custom}).status_code == 200
    assert client.get("/dashboard/layout").json()["widgets"] == custom

    assert api.act_as(bob).get("/dashboard/layout").json()["widgets"] == default_widgets


def test_manual_price_refresh_only_touches_own_assets(owners, monkeypatch):
    monkeypatch.setattr(pricing, "_cache_lookup", lambda *args, **kwargs: None)
    monkeypatch.setattr(pricing, "fetch_stock_price", lambda client, symbol: Decimal(42))

    api, alice, bob = owners
    for user, symbol in ((alice, "AAA"), (bob, "BBB")):
        client = api.act_as(user)
        account = _create_account(client)
        client.post(
            "/assets",
            json={"account_id": account, "name": symbol, "symbol": symbol, "asset_class": "stock", "quantity": "1", "unit_cost": "10"},
        )

    result = api.act_as(alice).post("/assets/refresh-prices").json()
    assert result["updated"] == ["AAA"]

    bob_assets = api.act_as(bob).get("/assets").json()
    assert bob_assets[0]["current_price"] is None
