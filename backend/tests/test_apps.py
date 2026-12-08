"""GET /apps and PATCH /apps/{id}: the server-side navigation and per-user app visibility."""

import pytest

from app.platform.apps import AppManifest, register_apps


@pytest.fixture
def users(api):
    return api, api.create_user("alice"), api.create_user("bob")


def _apps(client) -> dict[str, dict]:
    return {app["id"]: app for app in client.get("/apps").json()}


def test_lists_every_app_in_navigation_order_all_on_by_default_but_the_assistant(users):
    api, alice, _ = users
    apps = api.act_as(alice).get("/apps").json()

    assert [app["id"] for app in apps] == [
        "pulse", "dashboard", "accounts", "cashflow", "liabilities", "envelopes", "insights", "assistant",
    ]
    assert {app["id"] for app in apps if not app["enabled"]} == {"assistant"}  # opt-in
    assert [app["route"] for app in apps] == [
        "/", "/dashboard", "/accounts", "/cashflow", "/liabilities", "/envelopes", "/insights", "/assistant",
    ]
    assert {app["id"]: app["can_hide"] for app in apps} == {
        "pulse": False,
        "dashboard": False,
        "accounts": False,
        "cashflow": True,
        "liabilities": True,
        "envelopes": True,
        "insights": True,
        "assistant": True,
    }


def test_hiding_an_app_is_per_user_and_reversible(users):
    api, alice, bob = users
    client = api.act_as(alice)

    response = client.patch("/apps/envelopes", json={"enabled": False})
    assert response.status_code == 200
    assert response.json()["enabled"] is False
    assert _apps(client)["envelopes"]["enabled"] is False

    assert _apps(api.act_as(bob))["envelopes"]["enabled"] is True

    client = api.act_as(alice)
    assert client.patch("/apps/envelopes", json={"enabled": True}).json()["enabled"] is True


def test_hiding_an_app_keeps_its_data(users):
    api, alice, _ = users
    client = api.act_as(alice)
    client.post("/envelopes", json={"name": "Groceries"})

    client.patch("/apps/envelopes", json={"enabled": False})
    client.patch("/apps/envelopes", json={"enabled": True})

    assert [e["name"] for e in client.get("/envelopes").json()] == ["Groceries"]


@pytest.mark.parametrize("app_id", ["pulse", "dashboard", "accounts"])
def test_apps_that_cant_be_hidden_refuse_it(users, app_id):
    api, alice, _ = users
    response = api.act_as(alice).patch(f"/apps/{app_id}", json={"enabled": False})
    assert response.status_code == 422
    assert _apps(api.act_as(alice))[app_id]["enabled"] is True


def test_unknown_app_is_404(users):
    api, alice, _ = users
    assert api.act_as(alice).patch("/apps/nope", json={"enabled": False}).status_code == 404


def test_registering_a_different_app_under_a_taken_id_fails():
    taken = AppManifest(id="envelopes", name="Other", icon="i-lucide-x", route="/other", order=99)
    with pytest.raises(ValueError):
        register_apps(taken)
