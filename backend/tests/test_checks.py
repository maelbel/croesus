"""Insights: practice checks — concentration, an oversized emergency fund, a mortgage costing more
than your investments return, investments behind the benchmark — in Pulse and on Insights, each on
both sides of its threshold; and Checks listing the other apps' observations."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.modules.insights import benchmark
from app.modules.wealth.models import Asset, AssetClass
from app.modules.wealth.services.price_history import Closes

TODAY = datetime.now(UTC).date()
TWO_YEARS_AGO = TODAY - timedelta(days=730)


@pytest.fixture
def alice(api):
    user = api.create_user("alice")
    return api, user, api.act_as(user)


def _account(client, type_, name, value=None, **extra) -> int:
    response = client.post("/accounts", json={"name": name, "type": type_, **extra})
    assert response.status_code == 201, response.text
    account = response.json()["id"]
    if value is not None:
        client.post("/valuations", json={"account_id": account, "date": TODAY.isoformat(), "value": value})
    return account


def _holding(api, user, account, name, symbol, quantity, price, asset_class=AssetClass.ETF) -> None:
    with api.session_factory() as db:
        db.add(Asset(user_id=user.id, account_id=account, name=name, symbol=symbol, asset_class=asset_class,
                     quantity=Decimal(quantity), unit_cost=Decimal(price), current_price=Decimal(price)))
        db.commit()


def _pulse(client, kind) -> list[dict]:
    return [i for i in client.get("/pulse").json()["items"] if i["kind"] == kind]


def _checks(client) -> list[dict]:
    return client.get("/insights").json()["checks"]


class TestConcentration:
    def _setup(self, alice, holding_value: int):
        api, user, client = alice
        _account(client, "checking", "Compte", str(100_000 - holding_value))
        pea = _account(client, "pea", "PEA", str(holding_value))
        _holding(api, user, pea, "Air Liquide", "AI.PA", 100, holding_value / 100, AssetClass.STOCK)
        return pea

    def test_a_holding_over_a_third_of_your_assets(self, alice):
        pea = self._setup(alice, 34_000)
        [item] = _pulse(alice[2], "holding_concentration")
        assert item["level"] == "warning"
        assert item["params"]["name"] == "Air Liquide"
        assert item["params"]["account_id"] == pea
        assert Decimal(item["params"]["share"]) == Decimal("34.00")
        assert Decimal(item["params"]["total_assets"]) == Decimal(100_000)

    def test_none_under_a_third(self, alice):
        self._setup(alice, 32_000)
        assert _pulse(alice[2], "holding_concentration") == []

    def test_summed_across_accounts_by_symbol(self, alice):
        api, user, client = alice
        _account(client, "checking", "Compte", "60000")
        pea = _account(client, "pea", "PEA", "20000")
        cto = _account(client, "brokerage", "CTO", "20000")
        _holding(api, user, pea, "Amundi MSCI World", "CW8", 40, 500)
        _holding(api, user, cto, "Amundi MSCI World", "cw8", 40, 500)  # 40,000 together: 40%
        [item] = _pulse(client, "holding_concentration")
        assert Decimal(item["params"]["value"]) == Decimal(40_000)

    def test_only_shares_funds_and_coins_with_a_price(self, alice):
        api, user, client = alice
        _account(client, "checking", "Compte", "10000")
        scpi = _account(client, "scpi", "SCPI", "90000")
        _holding(api, user, scpi, "Parts Corum", None, 100, 900, AssetClass.OTHER)
        with api.session_factory() as db:
            db.add(Asset(user_id=user.id, account_id=scpi, name="Unpriced", symbol="XX", asset_class=AssetClass.STOCK,
                         quantity=Decimal(1000), unit_cost=Decimal(90)))
            db.commit()
        assert _pulse(client, "holding_concentration") == []


class TestEmergencyFund:
    def _setup(self, client, fund_value: str):
        checking = _account(client, "checking", "Compte")
        _account(client, "regulated_savings", "Livret A", fund_value, savings_kind="livret_a", is_emergency_fund=True)
        # 1,000 spent in each of the last 6 complete months.
        month = TODAY.replace(day=1)
        for _ in range(6):
            month = (month - timedelta(days=1)).replace(day=1)
            client.post("/cashflow/transactions", json={"account_id": checking, "date": month.replace(day=10).isoformat(),
                                                        "amount": "-1000.00", "label": "CB COURSES"})

    def test_over_12_months_of_spending(self, alice):
        client = alice[2]
        self._setup(client, "13000.00")
        [item] = _pulse(client, "emergency_fund_large")
        assert item["level"] == "hint"
        assert Decimal(item["params"]["months"]) == Decimal("13.00")
        assert Decimal(item["params"]["monthly_spending"]) == Decimal("1000.00")
        assert item["params"]["accounts"] == "Livret A"

    def test_none_at_or_under_12_months(self, alice):
        client = alice[2]
        self._setup(client, "11000.00")
        assert _pulse(client, "emergency_fund_large") == []

    def test_none_without_spending_to_compare_with(self, alice):
        client = alice[2]
        _account(client, "regulated_savings", "Livret A", "50000.00", savings_kind="livret_a", is_emergency_fund=True)
        assert _pulse(client, "emergency_fund_large") == []


def _invest(client, since=TWO_YEARS_AGO) -> None:
    """1,000 paid into a PEA on `since`, worth 1,210 today: 10% a year from two years ago."""
    checking = _account(client, "checking", "Compte")
    pea = _account(client, "pea", "PEA", "1210.00")
    tx = client.post("/cashflow/transactions", json={"account_id": checking, "date": since.isoformat(),
                                                     "amount": "-1000.00", "label": "VIR PEA"}).json()
    client.post(f"/cashflow/transactions/{tx['id']}/contribution", json={"account_id": pea})


class TestMortgageAboveReturn:

    def _loan(self, client, rate: str, type_="mortgage") -> int:
        response = client.post("/liabilities", json={"name": "Prêt immo", "type": type_, "initial_amount": "200000",
                                                     "remaining_amount": "150000", "interest_rate": rate})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def test_a_mortgage_costing_more_than_your_investments_return(self, alice):
        client = alice[2]
        _invest(client)
        loan = self._loan(client, "12.000")
        [item] = _pulse(client, "mortgage_above_return")
        assert item["level"] == "hint"
        assert item["params"]["liability_id"] == loan
        assert Decimal(item["params"]["rate"]) == Decimal("12.00")
        assert Decimal(item["params"]["yours"]) == Decimal("10.00")
        assert item["params"]["since"] == TWO_YEARS_AGO.isoformat()

    def test_none_when_the_rate_is_below(self, alice):
        client = alice[2]
        _invest(client)
        self._loan(client, "3.000")
        assert _pulse(client, "mortgage_above_return") == []

    def test_only_mortgages(self, alice):
        client = alice[2]
        _invest(client)
        self._loan(client, "12.000", "consumer_loan")
        assert _pulse(client, "mortgage_above_return") == []

    def test_none_under_a_year_of_history(self, alice):
        client = alice[2]
        _invest(client, TODAY - timedelta(days=200))
        self._loan(client, "12.000")
        assert _pulse(client, "mortgage_above_return") == []


class TestBehindBenchmark:
    def _expect(self, client, rate: str) -> None:
        assert client.put("/insights/benchmark", json={"kind": "rate", "rate": rate}).status_code == 200

    def test_over_2_points_a_year_behind(self, alice):
        client = alice[2]
        _invest(client)
        self._expect(client, "0.121")
        [item] = _pulse(client, "benchmark_behind")
        assert item["level"] == "hint"
        assert item["params"]["benchmark_kind"] == "rate"
        assert Decimal(item["params"]["yours"]) == Decimal("10.00")
        assert Decimal(item["params"]["theirs"]) == Decimal("12.10")
        assert Decimal(item["params"]["gap"]) == Decimal("2.10")
        assert item["params"]["since"] == TWO_YEARS_AGO.isoformat()

    def test_none_at_or_under_2_points(self, alice):
        client = alice[2]
        _invest(client)
        self._expect(client, "0.119")
        assert _pulse(client, "benchmark_behind") == []

    def test_none_when_ahead(self, alice):
        client = alice[2]
        _invest(client)
        self._expect(client, "0.03")
        assert _pulse(client, "benchmark_behind") == []

    def test_behind_an_index(self, alice, monkeypatch):
        client = alice[2]
        _invest(client)
        days = [TWO_YEARS_AGO - timedelta(days=1), TODAY]
        fixed = Closes("EUR", days, [Decimal(100), Decimal(144)])  # 20% a year
        monkeypatch.setattr(benchmark, "closes_in", lambda db, symbol, start, currency, today=None: fixed)
        [item] = _pulse(client, "benchmark_behind")
        assert (item["params"]["benchmark_kind"], item["params"]["benchmark"]) == ("index", "MSCI World")
        assert Decimal(item["params"]["theirs"]) == Decimal("20.00")

    def test_none_without_the_index_prices(self, alice):
        client = alice[2]
        _invest(client)  # the index is the default benchmark, and prices are offline in tests
        assert _pulse(client, "benchmark_behind") == []

    def test_none_under_a_year_of_history(self, alice):
        client = alice[2]
        _invest(client, TODAY - timedelta(days=200))
        self._expect(client, "0.5")
        assert _pulse(client, "benchmark_behind") == []


class TestOnInsights:
    def test_listed_warnings_first(self, alice):
        api, user, client = alice
        _account(client, "checking", "Compte", "50000")
        pea = _account(client, "pea", "PEA", "50000")
        _holding(api, user, pea, "Air Liquide", "AI.PA", 100, 500, AssetClass.STOCK)
        client.put("/insights/wrappers", json={"lep_eligible": True})
        kinds = [(c["kind"], c["level"]) for c in _checks(client)]
        assert kinds == [("holding_concentration", "warning"), ("wrapper_unused", "hint")]

    def test_hidden_with_the_insights_app(self, alice):
        api, user, client = alice
        _account(client, "checking", "Compte", "50000")
        pea = _account(client, "pea", "PEA", "50000")
        _holding(api, user, pea, "Air Liquide", "AI.PA", 100, 500, AssetClass.STOCK)
        client.patch("/apps/insights", json={"enabled": False})
        assert _pulse(client, "holding_concentration") == []

    def _other_apps(self, client) -> int:
        """An account last valued 60 days ago, and an envelope overspent this month; returns the
        checking account spent from."""
        savings = _account(client, "regulated_savings", "Livret A", savings_kind="livret_a")
        client.post("/valuations", json={"account_id": savings, "date": (TODAY - timedelta(days=60)).isoformat(), "value": "500"})
        account = _account(client, "checking", "Compte")
        categories = {c["key"]: c["id"] for c in client.get("/cashflow/categories").json()}
        client.post("/envelopes", json={"name": "Restaurants", "target_amount": "150.00",
                                                   "category_ids": [categories["food.restaurants"]]})
        client.post("/cashflow/transactions", json={"account_id": account, "date": TODAY.isoformat(), "amount": "-192.10",
                                                    "label": "CB CHEZ PAULETTE", "category_id": categories["food.restaurants"]})
        return account

    def test_lists_other_apps_observations_warnings_first(self, alice):
        client = alice[2]
        self._other_apps(client)
        client.put("/insights/wrappers", json={"lep_eligible": True})
        checks = [(c["app"], c["kind"], c["level"]) for c in _checks(client)]
        assert checks[0] == ("envelopes", "envelope_overspent", "warning")
        assert set(checks[1:]) == {("accounts", "stale_valuation", "hint"), ("insights", "wrapper_unused", "hint")}

    def test_only_the_practice_observations_of_other_apps(self, alice):
        client = alice[2]
        account = self._other_apps(client)
        client.post("/cashflow/transactions", json={"account_id": account, "date": TODAY.isoformat(), "amount": "-12.00",
                                                    "label": "CB DIVERS"})
        kinds = {c["kind"] for c in _checks(client)}
        assert kinds == {"envelope_overspent", "stale_valuation"}  # not uncategorized, low balance...
        assert "uncategorized" in {i["kind"] for i in client.get("/pulse").json()["items"]}

    def test_hiding_an_app_hides_its_checks(self, alice):
        client = alice[2]
        self._other_apps(client)
        client.patch("/apps/envelopes", json={"enabled": False})
        assert [c["kind"] for c in _checks(client)] == ["stale_valuation"]
        client.put("/insights/wrappers", json={"lep_eligible": True})
        assert "wrapper_unused" in {c["kind"] for c in _checks(client)}
        client.patch("/apps/insights", json={"enabled": False})
        assert [c["kind"] for c in _checks(client)] == ["stale_valuation"]  # Accounts can't be hidden
