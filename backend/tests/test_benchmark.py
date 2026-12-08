"""Insights: performance vs index — XIRR, the same money in an index, and its cached prices."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.modules.insights import benchmark, routes
from app.modules.wealth.models import PriceHistory
from app.modules.wealth.services import price_history
from app.modules.wealth.services.price_history import (
    Closes,
    PriceHistoryUnavailableError,
    UnknownSymbolError,
)

TODAY = datetime.now(UTC).date()
TWO_YEARS_AGO = TODAY - timedelta(days=730)


@pytest.fixture
def user(api):
    return api.act_as(api.create_user("alice"))


def _account(client, type_="checking", name="Compte") -> int:
    response = client.post("/accounts", json={"name": name, "type": type_})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _value(client, account, value, day=TODAY) -> None:
    client.post("/valuations", json={"account_id": account, "date": day.isoformat(), "value": value})


def _contribute(client, checking, account, amount, day) -> None:
    response = client.post(
        "/cashflow/transactions",
        json={"account_id": checking, "date": day.isoformat(), "amount": f"-{amount}", "label": "VIR PEA"},
    )
    client.post(f"/cashflow/transactions/{response.json()['id']}/contribution", json={"account_id": account})


def _prices(monkeypatch, closes: dict[date, str]) -> None:
    days = sorted(closes)
    fixed = Closes("EUR", days, [Decimal(closes[d]) for d in days])
    monkeypatch.setattr(benchmark, "closes_in", lambda db, symbol, start, currency, today=None: fixed)


class TestXirr:
    def test_matches_a_hand_calculated_case(self):
        # 1,000 paid in on 1 Jan 2025 and 1 Jul 2025, 2,200 back on 1 Jan 2026: r solves
        # 1000·(1+r) + 1000·(1+r)^(184/365) = 2200, about 13.44% a year.
        rate = benchmark.xirr([(date(2025, 1, 1), -1000), (date(2025, 7, 1), -1000), (date(2026, 1, 1), 2200)])
        assert rate == pytest.approx(0.13438, abs=1e-4)
        assert 1000 * (1 + rate) + 1000 * (1 + rate) ** (184 / 365) == pytest.approx(2200, abs=0.01)

    def test_one_year_doubling_is_100_percent(self):
        assert benchmark.xirr([(date(2024, 1, 1), -100), (date(2024, 12, 31), 200)]) == pytest.approx(1.0, abs=1e-3)

    def test_a_loss(self):
        assert benchmark.xirr([(date(2024, 1, 1), -100), (date(2024, 12, 31), 90)]) == pytest.approx(-0.1, abs=1e-3)

    def test_no_answer_when_the_flows_are_all_one_way(self):
        assert benchmark.xirr([(date(2024, 1, 1), -100), (date(2025, 1, 1), -100)]) is None


class TestComparison:
    def test_your_return_next_to_the_same_money_in_the_index(self, user, monkeypatch):
        checking, pea = _account(user), _account(user, "pea", "PEA")
        _contribute(user, checking, pea, "1000.00", TWO_YEARS_AGO)
        _value(user, pea, "1210.00")
        # The index went from 100 to 110: the same 1,000 would be 1,100 today.
        _prices(monkeypatch, {TWO_YEARS_AGO - timedelta(days=1): "100", TODAY: "110"})

        body = user.get("/insights/benchmark").json()
        assert body["choice"] == {"kind": "index", "index": "msci_world", "symbol": None, "rate": None}
        assert body["label"] == "MSCI World"
        assert body["symbol"] == "IWDA.AS"
        assert body["since"] == TWO_YEARS_AGO.isoformat()
        assert body["yearly"] is True
        assert Decimal(body["value"]) == Decimal("1210.00")
        assert Decimal(body["benchmark_value"]) == Decimal("1100.00")
        assert float(body["yours"]) == pytest.approx(0.1, abs=1e-3)  # 1,000 → 1,210 in two years
        assert float(body["benchmark_return"]) == pytest.approx(0.0488, abs=1e-3)  # → 1,100
        assert float(body["gap"]) == pytest.approx(float(body["yours"]) - float(body["benchmark_return"]), abs=1e-4)
        assert body["points"][0]["paid_in"] == "1000.00"
        assert body["points"][-1]["date"] == TODAY.isoformat()
        assert body["available"] is True

    def test_under_a_year_shows_the_total_return(self, user, monkeypatch):
        checking, pea = _account(user), _account(user, "pea", "PEA")
        _contribute(user, checking, pea, "1000.00", TODAY - timedelta(days=100))
        _value(user, pea, "1032.00")
        _prices(monkeypatch, {TODAY - timedelta(days=101): "50", TODAY: "52.05"})

        body = user.get("/insights/benchmark").json()
        assert body["yearly"] is False
        assert Decimal(body["yours"]) == Decimal("0.032")
        assert Decimal(body["benchmark_return"]) == Decimal("0.041")

    def test_an_expected_yearly_return(self, user):
        checking, pea = _account(user), _account(user, "pea", "PEA")
        _contribute(user, checking, pea, "1000.00", TWO_YEARS_AGO)
        _value(user, pea, "1210.00")
        assert user.put("/insights/benchmark", json={"kind": "rate", "rate": "0.05"}).status_code == 200

        body = user.get("/insights/benchmark").json()
        assert body["choice"]["kind"] == "rate"
        assert body["symbol"] is None
        assert float(body["benchmark_return"]) == pytest.approx(0.05, abs=1e-3)
        assert float(body["benchmark_value"]) == pytest.approx(1000 * 1.05 ** 2, abs=0.05)

    def test_prices_unavailable_still_show_your_return(self, user, monkeypatch):
        checking, pea = _account(user), _account(user, "pea", "PEA")
        _contribute(user, checking, pea, "1000.00", TWO_YEARS_AGO)
        _value(user, pea, "1210.00")

        def unreachable(*args, **kwargs):
            raise PriceHistoryUnavailableError("offline")

        monkeypatch.setattr(benchmark, "closes_in", unreachable)
        body = user.get("/insights/benchmark").json()
        assert body["available"] is False
        assert body["benchmark_return"] is None
        assert body["gap"] is None
        assert float(body["yours"]) == pytest.approx(0.1, abs=1e-3)
        assert all(point["benchmark"] is None for point in body["points"])

    def test_one_account_or_all(self, user, monkeypatch):
        checking, pea, life = _account(user), _account(user, "pea", "PEA"), _account(user, "life_insurance", "AV")
        _contribute(user, checking, pea, "1000.00", TWO_YEARS_AGO)
        _contribute(user, checking, life, "500.00", TWO_YEARS_AGO)
        _value(user, pea, "1210.00")
        _value(user, life, "500.00")
        _prices(monkeypatch, {TWO_YEARS_AGO: "100", TODAY: "110"})

        everything = user.get("/insights/benchmark").json()
        assert Decimal(everything["paid_in"]) == Decimal("1500.00")
        assert {a["account_name"] for a in everything["accounts"]} == {"PEA", "AV"}
        one = user.get(f"/insights/benchmark?account_id={life}").json()
        assert one["account_id"] == life
        assert Decimal(one["paid_in"]) == Decimal("500.00")
        assert float(one["yours"]) == pytest.approx(0, abs=1e-6)

    def test_money_already_in_the_account_counts_as_paid_in(self, user, monkeypatch):
        checking, pea = _account(user), _account(user, "pea", "PEA")
        # Worth 10,000 two years ago, before its first linked contribution of 1,000 a year ago.
        _value(user, pea, "10000.00", TWO_YEARS_AGO)
        _contribute(user, checking, pea, "1000.00", TODAY - timedelta(days=365))
        _value(user, pea, "12100.00")
        _prices(monkeypatch, {TWO_YEARS_AGO: "100", TODAY: "100"})

        body = user.get("/insights/benchmark").json()
        assert body["since"] == TWO_YEARS_AGO.isoformat()
        assert Decimal(body["opening"]) == Decimal("10000.00")
        assert Decimal(body["paid_in"]) == Decimal("11000.00")
        assert Decimal(body["benchmark_value"]) == Decimal("11000.00")  # a flat index
        assert 0.04 < float(body["yours"]) < 0.06  # not +1,110%

    def test_nothing_to_compare_without_contributions(self, user):
        pea = _account(user, "pea", "PEA")
        _value(user, pea, "1000.00")
        body = user.get("/insights/benchmark").json()
        assert body["since"] is None
        assert body["points"] == []
        assert body["accounts"] == []
        assert body["yours"] is None


class TestChoice:
    def test_an_index(self, user):
        response = user.put("/insights/benchmark", json={"kind": "index", "index": "cac40"})
        assert response.json() == {"kind": "index", "index": "cac40", "symbol": None, "rate": None}
        assert user.get("/insights/benchmark").json()["symbol"] == "^FCHI"

    def test_an_unknown_index_is_refused(self, user):
        assert user.put("/insights/benchmark", json={"kind": "index", "index": "nikkei"}).status_code == 422

    def test_a_symbol_yahoo_knows(self, user, monkeypatch):
        monkeypatch.setattr(routes, "daily_closes", lambda db, symbol, start: None)
        response = user.put("/insights/benchmark", json={"kind": "symbol", "symbol": "cw8.pa"})
        assert response.json()["symbol"] == "CW8.PA"
        assert user.get("/insights/benchmark").json()["label"] == "CW8.PA"

    def test_a_symbol_yahoo_doesnt_know_is_refused(self, user, monkeypatch):
        def unknown(db, symbol, start):
            raise UnknownSymbolError(symbol)

        monkeypatch.setattr(routes, "daily_closes", unknown)
        assert user.put("/insights/benchmark", json={"kind": "symbol", "symbol": "NOPE"}).status_code == 422

    def test_a_rate_is_bounded(self, user):
        assert user.put("/insights/benchmark", json={"kind": "rate", "rate": "0.9"}).status_code == 422

    def test_each_user_has_their_own(self, api):
        alice, bob = api.create_user("alice"), api.create_user("bob")
        api.act_as(alice).put("/insights/benchmark", json={"kind": "index", "index": "sp500"})
        assert api.act_as(bob).get("/insights/benchmark").json()["choice"]["index"] == "msci_world"
        assert api.act_as(alice).get("/insights/benchmark").json()["choice"]["index"] == "sp500"


class TestPriceHistory:
    def test_fetched_once_a_day_then_only_the_missing_days(self, db_session, monkeypatch):
        calls = []

        def fake_fetch(symbol, start, end):
            calls.append((symbol, start, end))
            days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
            return "EUR", [(day, Decimal(100 + i)) for i, day in enumerate(days)]

        monkeypatch.setattr(price_history, "fetch_daily_closes", fake_fetch)
        start = date(2026, 1, 10)
        first = price_history.daily_closes(db_session, "IWDA.AS", start, today=date(2026, 2, 1))
        assert len(calls) == 1
        assert calls[0][1] == start - timedelta(days=7)
        assert first.on(date(2026, 2, 1)) is not None

        price_history.daily_closes(db_session, "IWDA.AS", start, today=date(2026, 2, 1))
        assert len(calls) == 1  # the same day: from what is stored

        # fetched_at is the real clock, so a later "today" is what triggers the next fetch.
        later = price_history.daily_closes(db_session, "IWDA.AS", start, today=TODAY + timedelta(days=1))
        assert len(calls) == 2
        assert calls[1][1] == date(2026, 2, 1)  # from the last stored day, not from the start again
        assert later.days[-1] == TODAY + timedelta(days=1)
        assert db_session.query(PriceHistory).filter(PriceHistory.date == date(2026, 2, 1)).count() == 1

    def test_stored_closes_are_used_when_yahoo_is_unreachable(self, db_session, monkeypatch):
        monkeypatch.setattr(price_history, "fetch_daily_closes", lambda s, a, b: ("EUR", [(a, Decimal(10))]))
        price_history.daily_closes(db_session, "^FCHI", date(2026, 1, 10), today=date(2026, 1, 20))

        def unreachable(symbol, start, end):
            raise PriceHistoryUnavailableError("offline")

        monkeypatch.setattr(price_history, "fetch_daily_closes", unreachable)
        closes = price_history.daily_closes(db_session, "^FCHI", date(2026, 1, 10), today=TODAY + timedelta(days=1))
        assert closes.closes == [Decimal(10)]
        with pytest.raises(PriceHistoryUnavailableError):
            price_history.daily_closes(db_session, "^GSPC", date(2026, 1, 10))

    def test_converted_day_by_day(self, db_session, monkeypatch):
        series = {
            "^GSPC": ("USD", [(date(2026, 1, 5), Decimal(110)), (date(2026, 1, 6), Decimal(120))]),
            "EURUSD=X": ("USD", [(date(2026, 1, 5), Decimal("1.10")), (date(2026, 1, 6), Decimal("1.20"))]),
        }
        monkeypatch.setattr(price_history, "fetch_daily_closes", lambda symbol, start, end: series[symbol])
        closes = price_history.closes_in(db_session, "^GSPC", date(2026, 1, 5), "EUR", today=date(2026, 1, 6))
        assert closes.currency == "EUR"
        assert closes.closes == [Decimal(100), Decimal(100)]

    def test_the_close_before_a_weekend(self):
        closes = Closes("EUR", [date(2026, 1, 2), date(2026, 1, 5)], [Decimal(1), Decimal(2)])
        assert closes.on(date(2026, 1, 4)) == Decimal(1)
        assert closes.on(date(2026, 1, 1)) is None
