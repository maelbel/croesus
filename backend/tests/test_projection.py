"""Insights: the net worth projection's saved choices — a target, a monthly saving, a yearly return."""

from decimal import Decimal

import pytest


@pytest.fixture
def user(api):
    return api.act_as(api.create_user("alice"))


def _projection(client) -> dict:
    return client.get("/insights").json()["projection"]


def test_defaults_until_you_choose(user):
    assert _projection(user) == {"target": None, "saving": None, "rate": None, "default_rate": "0.03"}


def test_saved_and_read_back(user):
    response = user.put("/insights/projection", json={"target": "250000", "saving": "720", "rate": "0.045"})
    assert response.status_code == 200
    projection = _projection(user)
    assert Decimal(projection["target"]) == Decimal(250000)
    assert Decimal(projection["saving"]) == Decimal(720)
    assert Decimal(projection["rate"]) == Decimal("0.045")


def test_a_field_not_sent_is_kept_and_null_goes_back_to_the_default(user):
    user.put("/insights/projection", json={"target": "250000", "saving": "720", "rate": "0.045"})
    user.put("/insights/projection", json={"saving": None})
    projection = _projection(user)
    assert projection["saving"] is None
    assert Decimal(projection["target"]) == Decimal(250000)
    assert Decimal(projection["rate"]) == Decimal("0.045")


@pytest.mark.parametrize("choice", [{"rate": "0.25"}, {"rate": "-0.2"}, {"saving": "-1"}, {"target": "-5"}])
def test_out_of_bounds_is_refused(user, choice):
    assert user.put("/insights/projection", json=choice).status_code == 422


def test_kept_beside_the_other_insights_choices(user):
    user.put("/insights/benchmark", json={"kind": "index", "index": "cac40"})
    user.put("/insights/wrappers", json={"lep_eligible": True})
    user.put("/insights/projection", json={"target": "100000"})
    assert user.get("/insights/benchmark").json()["choice"]["index"] == "cac40"
    assert next(w for w in user.get("/insights").json()["wrappers"]["items"] if w["key"] == "lep")["eligible"] is True


def test_each_user_has_their_own(api):
    alice, bob = api.create_user("alice"), api.create_user("bob")
    api.act_as(alice).put("/insights/projection", json={"target": "100000"})
    assert api.act_as(bob).get("/insights").json()["projection"]["target"] is None
