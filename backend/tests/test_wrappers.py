"""Insights: wrappers you could open, your eligibility and "Not for me", and the Pulse hint."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

TODAY = datetime.now(UTC).date()


@pytest.fixture
def user(api):
    return api.act_as(api.create_user("alice"))


def _account(client, type_, name, value=None, **extra) -> int:
    response = client.post("/accounts", json={"name": name, "type": type_, **extra})
    assert response.status_code == 201, response.text
    account = response.json()["id"]
    if value is not None:
        client.post("/valuations", json={"account_id": account, "date": TODAY.isoformat(), "value": value})
    return account


def _wrappers(client) -> dict[str, dict]:
    return {w["key"]: w for w in client.get("/insights").json()["wrappers"]["items"]}


def _hints(client) -> list[dict]:
    return [i for i in client.get("/pulse").json()["items"] if i["kind"] == "wrapper_unused"]


class TestStatus:
    def test_every_wrapper_is_missing_without_accounts(self, user):
        wrappers = _wrappers(user)
        assert list(wrappers) == ["livret_a", "ldds", "lep", "pea", "life_insurance", "per"]
        assert {w["status"] for w in wrappers.values()} == {"missing"}
        assert Decimal(wrappers["lep"]["ceiling"]) == Decimal(10_000)
        assert wrappers["lep"]["income_tested"] is True
        assert wrappers["lep"]["eligible"] is False
        assert wrappers["pea"]["eligible"] is None
        assert wrappers["life_insurance"]["ceiling"] is None

    def test_opened_empty_or_missing(self, user):
        _account(user, "regulated_savings", "Livret A", "8200.00", savings_kind="livret_a")
        _account(user, "pea", "PEA", "0.00")
        _account(user, "per", "PER")  # no valuation yet
        _account(user, "regulated_savings", "Livret jeune", "500.00", savings_kind="other")
        wrappers = _wrappers(user)
        assert wrappers["livret_a"]["status"] == "opened"
        assert wrappers["pea"]["status"] == "empty"
        assert wrappers["per"]["status"] == "empty"
        assert wrappers["ldds"]["status"] == "missing"

    def test_one_funded_account_is_enough(self, user):
        _account(user, "life_insurance", "AV 1", "0.00")
        _account(user, "life_insurance", "AV 2", "1000.00")
        assert _wrappers(user)["life_insurance"]["status"] == "opened"

    def test_the_per_rules_come_along(self, user):
        per = user.get("/insights").json()["wrappers"]["per"]
        assert Decimal(per["income_share"]) == Decimal("0.10")
        assert Decimal(per["floor"]) == Decimal(4710)
        assert Decimal(per["cap"]) == Decimal(37680)


class TestPer:
    def test_a_per_is_an_investment_account(self, user):
        _account(user, "per", "PER Linxea", "5000.00")
        names = [a["account_name"] for a in user.get("/insights").json()["investments"]["accounts"]]
        assert names == ["PER Linxea"]


class TestChoices:
    def test_eligibility_and_not_for_me_are_saved(self, user):
        response = user.put("/insights/wrappers", json={"lep_eligible": True, "hidden": ["per", "pea", "per"]})
        assert response.status_code == 200
        wrappers = {w["key"]: w for w in response.json()["items"]}
        assert wrappers["lep"]["eligible"] is True
        assert wrappers["per"]["hidden"] is True
        assert wrappers["pea"]["hidden"] is True
        # Each field is changed only when sent.
        user.put("/insights/wrappers", json={"hidden": []})
        wrappers = _wrappers(user)
        assert wrappers["lep"]["eligible"] is True
        assert not any(w["hidden"] for w in wrappers.values())

    def test_an_unknown_wrapper_is_refused(self, user):
        assert user.put("/insights/wrappers", json={"hidden": ["pel"]}).status_code == 422

    def test_kept_beside_the_benchmark_choice(self, user):
        user.put("/insights/benchmark", json={"kind": "index", "index": "cac40"})
        user.put("/insights/wrappers", json={"lep_eligible": True})
        assert user.get("/insights/benchmark").json()["choice"]["index"] == "cac40"


class TestPulseHint:
    def test_none_until_you_say_you_are_eligible(self, user):
        assert _hints(user) == []
        user.put("/insights/wrappers", json={"lep_eligible": True})
        [hint] = _hints(user)
        assert hint["level"] == "hint"
        assert hint["params"]["wrapper"] == "lep"
        assert hint["params"]["status"] == "missing"

    def test_an_empty_lep_still_counts_as_unused(self, user):
        _account(user, "regulated_savings", "LEP", "0.00", savings_kind="lep")
        user.put("/insights/wrappers", json={"lep_eligible": True})
        assert _hints(user)[0]["params"]["status"] == "empty"

    def test_gone_once_opened_or_hidden(self, user):
        user.put("/insights/wrappers", json={"lep_eligible": True, "hidden": ["lep"]})
        assert _hints(user) == []
        user.put("/insights/wrappers", json={"hidden": []})
        _account(user, "regulated_savings", "LEP", "3000.00", savings_kind="lep")
        assert _hints(user) == []

    def test_hidden_with_the_insights_app(self, user):
        user.put("/insights/wrappers", json={"lep_eligible": True})
        user.patch("/apps/insights", json={"enabled": False})
        assert _hints(user) == []
