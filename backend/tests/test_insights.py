"""Insights: contributions vs performance, tax-wrapper ceilings, and the Pulse item near one."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

TODAY = datetime.now(UTC).date()


@pytest.fixture
def user(api):
    return api.act_as(api.create_user("alice"))


def _account(client, type_="checking", name="Compte", **extra) -> int:
    response = client.post("/accounts", json={"name": name, "type": type_, **extra})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _value(client, account, value, day=TODAY) -> None:
    client.post("/valuations", json={"account_id": account, "date": day.isoformat(), "value": value})


def _tx(client, account, amount, label="VIR", day=TODAY) -> dict:
    response = client.post(
        "/cashflow/transactions", json={"account_id": account, "date": day.isoformat(), "amount": amount, "label": label}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _contribute(client, checking, account, amount, day=TODAY) -> None:
    transaction = _tx(client, checking, f"-{amount}", "VIR PEA", day)
    client.post(f"/cashflow/transactions/{transaction['id']}/contribution", json={"account_id": account})


class TestSavingsKind:
    def test_set_on_a_regulated_savings_account_and_read_back(self, user):
        livret = _account(user, "regulated_savings", "Livret A", savings_kind="livret_a")
        assert next(a for a in user.get("/accounts").json() if a["id"] == livret)["savings_kind"] == "livret_a"
        user.patch(f"/accounts/{livret}", json={"savings_kind": "ldds"})
        assert next(a for a in user.get("/accounts").json() if a["id"] == livret)["savings_kind"] == "ldds"

    def test_optional(self, user):
        checking = _account(user)
        assert next(a for a in user.get("/accounts").json() if a["id"] == checking)["savings_kind"] is None


class TestContributionsVsPerformance:
    def test_per_account_and_in_total(self, user):
        checking = _account(user)
        pea = _account(user, "pea", "PEA")
        life = _account(user, "life_insurance", "Assurance-vie")
        _value(user, pea, "28540.20")
        _value(user, life, "8389.23")
        _contribute(user, checking, pea, "21500.00")
        _contribute(user, checking, life, "9000.00")

        investments = user.get("/insights").json()["investments"]
        by_name = {a["account_name"]: a for a in investments["accounts"]}
        assert Decimal(by_name["PEA"]["paid_in"]) == Decimal("21500.00")
        assert Decimal(by_name["PEA"]["market"]) == Decimal("7040.20")
        assert Decimal(by_name["Assurance-vie"]["market"]) == Decimal("-610.77")
        assert Decimal(investments["value"]) == Decimal("36929.43")
        assert Decimal(investments["paid_in"]) == Decimal("30500.00")
        assert Decimal(investments["market"]) == Decimal("6429.43")
        assert investments["counted"] == 2

    def test_an_account_without_contributions_is_listed_but_left_out_of_the_totals(self, user):
        brokerage = _account(user, "brokerage", "Compte-titres")
        _value(user, brokerage, "5000")
        investments = user.get("/insights").json()["investments"]
        assert investments["accounts"][0]["paid_in"] is None
        assert investments["accounts"][0]["market"] is None
        assert Decimal(investments["value"]) == 0
        assert investments["counted"] == 0

    def test_cash_and_property_are_not_investments(self, user):
        _account(user)
        _account(user, "real_estate", "Appartement")
        assert user.get("/insights").json()["investments"]["accounts"] == []


class TestCeilings:
    def test_pea_counts_its_contributions(self, user):
        checking = _account(user)
        pea = _account(user, "pea", "PEA", opened_at="2019-03-12")
        _value(user, pea, "28540.20")
        _contribute(user, checking, pea, "21500.00")
        [ceiling] = user.get("/insights").json()["ceilings"]
        assert (Decimal(ceiling["used"]), Decimal(ceiling["ceiling"])) == (Decimal("21500.00"), Decimal(150000))
        assert ceiling["basis"] == "contributions"
        assert ceiling["five_years"] == "2024-03-12"

    def test_regulated_savings_count_their_balance_less_interest(self, user):
        livret = _account(user, "regulated_savings", "Livret A", savings_kind="livret_a")
        checking = _account(user)
        _value(user, livret, "8591.55")
        _tx(user, livret, "391.55", "INTERETS 2025", TODAY - timedelta(days=200))  # interest: not a transfer
        _tx(user, checking, "-500.00", "VIR LIVRET A", TODAY - timedelta(days=10))
        _tx(user, livret, "500.00", "VIR COMPTE", TODAY - timedelta(days=10))  # paired as a transfer: a deposit

        [ceiling] = user.get("/insights").json()["ceilings"]
        assert Decimal(ceiling["used"]) == Decimal("8200.00")
        assert Decimal(ceiling["ceiling"]) == Decimal(22950)
        assert Decimal(ceiling["left"]) == Decimal("14750.00")
        assert ceiling["basis"] == "balance_less_interest"

    def test_closest_to_its_ceiling_first_and_unknown_kinds_left_out(self, user):
        ldds = _account(user, "regulated_savings", "LDDS", savings_kind="ldds")
        livret = _account(user, "regulated_savings", "Livret A", savings_kind="livret_a")
        other = _account(user, "regulated_savings", "Livret jeune", savings_kind="other")
        unset = _account(user, "regulated_savings", "Livret")
        for account, value in ((ldds, "11640"), (livret, "8200"), (other, "1000"), (unset, "500")):
            _value(user, account, value)
        assert [c["account_name"] for c in user.get("/insights").json()["ceilings"]] == ["LDDS", "Livret A"]


class TestPulse:
    def _items(self, user):
        return [i for i in user.get("/pulse").json()["items"] if i["kind"].startswith("ceiling_")]

    def test_warns_within_5_percent_of_a_ceiling(self, user):
        ldds = _account(user, "regulated_savings", "LDDS", savings_kind="ldds")
        _value(user, ldds, "11640")
        [item] = self._items(user)
        assert (item["kind"], item["level"]) == ("ceiling_near", "warning")
        assert Decimal(item["params"]["left"]) == Decimal(360)

    def test_says_when_one_is_reached(self, user):
        lep = _account(user, "regulated_savings", "LEP", savings_kind="lep")
        _value(user, lep, "10000")
        [item] = self._items(user)
        assert item["kind"] == "ceiling_reached"

    def test_quiet_further_away(self, user):
        livret = _account(user, "regulated_savings", "Livret A", savings_kind="livret_a")
        _value(user, livret, "8200")
        assert self._items(user) == []

    def test_gone_when_insights_is_hidden(self, user):
        lep = _account(user, "regulated_savings", "LEP", savings_kind="lep")
        _value(user, lep, "10000")
        assert user.patch("/apps/insights", json={"enabled": False}).status_code == 200
        assert self._items(user) == []
