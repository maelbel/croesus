"""Monthly income and spending, spending by category, and the cross-app panels' endpoints."""

from datetime import UTC, date, datetime

import pytest

import app.modules.cashflow.routes.recurring as recurring_routes
import app.modules.cashflow.routes.stats as stats_routes
import app.modules.cashflow.services.recurring as recurring_service
from app.modules.cashflow.services.stats import add_months

TODAY = date(2026, 11, 4)


@pytest.fixture
def client(api, monkeypatch):
    for module in (stats_routes, recurring_routes, recurring_service):
        monkeypatch.setattr(module, "today", lambda: TODAY)
    return api.act_as(api.create_user("alice"))


@pytest.fixture
def categories(client) -> dict[str, int]:
    return {c["key"]: c["id"] for c in client.get("/cashflow/categories").json()}


def _account(client, name="Compte courant", type_="checking", currency="EUR") -> int:
    return client.post("/accounts", json={"name": name, "type": type_, "currency": currency}).json()["id"]


def _tx(client, account: int, amount: str, day: date, label: str = "CB", **extra) -> dict:
    response = client.post(
        "/cashflow/transactions",
        json={"account_id": account, "date": day.isoformat(), "amount": amount, "label": label, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize(
    ("month", "count", "expected"),
    [(date(2026, 11, 1), -10, date(2026, 1, 1)), (date(2026, 11, 1), 2, date(2027, 1, 1)), (date(2026, 1, 1), -1, date(2025, 12, 1))],
)
def test_add_months(month, count, expected):
    assert add_months(month, count) == expected


class TestMonthly:
    def test_income_spending_and_savings_rate_per_month(self, client):
        checking = _account(client)
        savings = _account(client, "Livret A", "regulated_savings")
        _tx(client, checking, "2450.00", date(2026, 10, 28), "SALAIRE")
        _tx(client, checking, "-780.00", date(2026, 10, 5), "LOYER")
        _tx(client, checking, "-1100.35", date(2026, 10, 20), "CB")
        # Moving money to your own savings is neither.
        _tx(client, checking, "-500.00", date(2026, 10, 29), "VIR LIVRET")
        _tx(client, savings, "500.00", date(2026, 10, 29), "VIR COMPTE")
        _tx(client, checking, "-40.00", date(2026, 11, 2), "CB")

        body = client.get("/cashflow/stats/monthly", params={"months": 3}).json()
        assert body["currency"] == "EUR"
        assert body["months"] == [
            {"month": "2026-09-01", "income": "0.00", "spending": "0.00", "net": "0.00", "savings_rate": None},
            {"month": "2026-10-01", "income": "2450.00", "spending": "1880.35", "net": "569.65", "savings_rate": "0.2325"},
            {"month": "2026-11-01", "income": "0.00", "spending": "40.00", "net": "-40.00", "savings_rate": None},
        ]
        # Averages skip the running month and the months before any activity.
        assert (body["average_income"], body["average_spending"]) == ("2450.00", "1880.35")

    def test_other_currencies_and_investment_accounts_are_left_out(self, client):
        _tx(client, _account(client, "US checking", currency="USD"), "-99.00", date(2026, 10, 3))
        _account(client, "PEA", "pea")
        body = client.get("/cashflow/stats/monthly", params={"months": 2}).json()
        assert body["months"][0]["spending"] == "0.00"
        assert body["average_spending"] is None

    def test_months_bounds(self, client):
        assert client.get("/cashflow/stats/monthly", params={"months": 1}).status_code == 422
        assert len(client.get("/cashflow/stats/monthly").json()["months"]) == 7


class TestByCategory:
    def test_rolled_up_to_top_level_categories_largest_first(self, client, categories):
        account = _account(client)
        _tx(client, account, "-400.00", date(2026, 10, 3), category_id=categories["food.groceries"])
        _tx(client, account, "-146.00", date(2026, 10, 9), category_id=categories["food.restaurants"])
        _tx(client, account, "-780.00", date(2026, 10, 5), category_id=categories["housing.rent"])
        _tx(client, account, "-12.00", date(2026, 10, 6))
        _tx(client, account, "2450.00", date(2026, 10, 28), category_id=categories["income.salary"])
        _tx(client, account, "-99.00", date(2026, 11, 1), category_id=categories["food.groceries"])

        body = client.get("/cashflow/stats/categories", params={"month": "2026-10-15"}).json()
        assert body["month"] == "2026-10-01"
        assert body["total"] == "1338.00"
        assert body["categories"] == [
            {"category_id": categories["housing"], "amount": "780.00"},
            {"category_id": categories["food"], "amount": "546.00"},
            {"category_id": None, "amount": "12.00"},
        ]

    def test_defaults_to_the_current_month(self, client):
        assert client.get("/cashflow/stats/categories").json()["month"] == "2026-11-01"


class TestPanels:
    def test_envelope_transactions_are_what_filled_it_this_month(self, client, categories):
        account = _account(client)
        envelope = client.post(
            "/envelopes", json={"name": "Courses", "target_amount": "450.00", "category_ids": [categories["food"]]}
        ).json()
        this_month = datetime.now(UTC).date().replace(day=1)
        filled = _tx(client, account, "-42.00", this_month, category_id=categories["food.groceries"])
        _tx(client, account, "-10.00", this_month, category_id=categories["leisure"])
        _tx(client, account, "-30.00", add_months(this_month, -1), category_id=categories["food.groceries"])

        rows = client.get(f"/envelopes/{envelope['id']}/transactions").json()
        assert [row["id"] for row in rows] == [filled["id"]]

        typed = client.post("/envelopes", json={"name": "Vacances"}).json()
        assert client.get(f"/envelopes/{typed['id']}/transactions").json() == []
        assert client.get("/envelopes/9999/transactions").status_code == 404

    def test_recurring_by_payee(self, client):
        account = _account(client)
        for month in (8, 9, 10):
            _tx(client, account, "-9.99", date(2026, month, 2), "PRLV MUSIQUE")
            _tx(client, account, "-19.99", date(2026, month, 3), "PRLV MOBILE")
        [music] = [r for r in client.post("/cashflow/recurring/detect").json() if r["payee_name"] == "MUSIQUE"]
        rows = client.get("/cashflow/recurring", params={"payee_id": music["payee_id"]}).json()
        assert [row["payee_name"] for row in rows] == ["MUSIQUE"]

    def test_payee_lists_the_loans_it_repays(self, client):
        account = _account(client)
        loan = client.post(
            "/liabilities", json={"name": "Prêt auto", "type": "consumer_loan", "initial_amount": "10000", "remaining_amount": "8000"}
        )
        assert loan.status_code == 201, loan.text
        payment = _tx(client, account, "-214.30", date(2026, 10, 10), "PRLV PRET AUTO")
        assert client.post(
            f"/cashflow/transactions/{payment['id']}/repayment", json={"liability_id": loan.json()["id"]}
        ).status_code == 200

        detail = client.get(f"/cashflow/payees/{payment['payee_id']}").json()
        assert detail["repaid_liability_ids"] == [loan.json()["id"]]
        assert detail["contribution_account_ids"] == []
