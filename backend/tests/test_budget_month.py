"""A month's budget (#189): income − fixed bills − savings, the spending budgets planned month by
month, and the quick ways to plan a month. Also regular transfers to your own accounts, which
recurring detection now follows as savings."""

from datetime import date
from decimal import Decimal

import pytest

import app.modules.budget.routes.envelopes as envelope_routes
import app.modules.budget.routes.left_to_spend as budget_routes
import app.modules.cashflow.routes.recurring as recurring_routes
import app.modules.cashflow.services.recurring as recurring_service

TODAY = date(2026, 11, 4)  # 30-day month: 27 days left, today included


@pytest.fixture
def user(api, monkeypatch):
    for module in (recurring_service, recurring_routes, budget_routes, envelope_routes):
        monkeypatch.setattr(module, "today", lambda: TODAY)
    return api.act_as(api.create_user("alice"))


def _account(client, name: str, type_: str) -> int:
    return client.post("/accounts", json={"name": name, "type": type_}).json()["id"]


def _tx(client, account: int, amount: str, label: str, day: date, **extra) -> dict:
    response = client.post(
        "/cashflow/transactions",
        json={"account_id": account, "date": day.isoformat(), "amount": amount, "label": label, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _save(client, checking: int, savings: int, day: date) -> None:
    """200 moved from checking to the Livret A: both halves, paired as a transfer."""
    _tx(client, checking, "-200.00", "VIR VERS LIVRET A", day)
    _tx(client, savings, "200.00", "VIR DEPUIS COMPTE COURANT", day)


@pytest.fixture
def household(user):
    """Rent, a subscription, a phone bill, a salary and 200 saved each month, all confirmed; a
    groceries envelope of 300 and 400 for everything else. Four days into November: the phone
    bill and the savings are done, groceries (60, 10 refunded) and a restaurant (40) spent."""
    checking = _account(user, "Compte courant", "checking")
    savings = _account(user, "Livret A", "regulated_savings")
    for month in (8, 9, 10):
        _tx(user, checking, "-780.00", "PRLV SEPA LOYER", date(2026, month, 5))
        _tx(user, checking, "-14.99", "PRLV SEPA STREAMFLIX", date(2026, month, 12))
        _tx(user, checking, "-19.99", "PRLV SEPA FORFAIT MOBILE", date(2026, month, 2))
        _tx(user, checking, "2450.00", "VIR SEPA SALAIRE", date(2026, month, 28))
        _save(user, checking, savings, date(2026, month, 3))
    for item in user.post("/cashflow/recurring/detect").json():
        assert user.post(f"/cashflow/recurring/{item['id']}/confirm").status_code == 200

    food = next(c["id"] for c in user.get("/cashflow/categories").json() if c["key"] == "food")
    groceries = user.post("/envelopes", json={"name": "Courses", "target_amount": "300", "category_ids": [food]}).json()
    user.put("/budget/settings", json={"everything_else_monthly": "400.00"})

    _tx(user, checking, "-19.99", "PRLV SEPA FORFAIT MOBILE", date(2026, 11, 2))
    _save(user, checking, savings, date(2026, 11, 3))
    _tx(user, checking, "-60.00", "CB SUPERMARCHE", date(2026, 11, 2), category_id=food)
    _tx(user, checking, "10.00", "REMB SUPERMARCHE", date(2026, 11, 3), category_id=food)
    _tx(user, checking, "-40.00", "CB RAMEN KODO", date(2026, 11, 3))
    return user, groceries["id"]


def _lines(month: dict) -> dict:
    return {line["name"]: (line["planned"], line["spent"], line["left"]) for line in month["lines"]}


class TestSavingsAreRecurring:
    def test_a_regular_transfer_to_your_own_account_is_savings_not_a_bill(self, household):
        client, _ = household
        recurring = {r["payee_name"]: r for r in client.get("/cashflow/recurring").json()}
        savings = [r for r in recurring.values() if r["savings"]]
        assert [(r["kind"], r["amount"]) for r in savings] == [("expense", "200.00")]
        # Its incoming half on the Livret A isn't income.
        assert [r["payee_name"] for r in recurring.values() if r["kind"] == "income"] == ["SALAIRE"]
        assert not any(r["savings"] for r in recurring.values() if r is not savings[0])

        subscriptions = client.get("/cashflow/recurring/subscriptions").json()
        assert sorted(s["payee_name"] for s in subscriptions["items"]) == ["FORFAIT MOBILE", "LOYER", "STREAMFLIX"]


class TestMonthPlan:
    def test_matches_a_hand_calculation(self, household):
        client, groceries = household
        month = client.get("/budget/months/2026-11").json()

        assert (month["month"], month["timing"], month["editable"]) == ("2026-11-01", "current", True)
        assert month["expected_income"] == "2450.00"
        assert month["fixed_bills"] == "814.98"  # 780 + 14.99 + 19.99
        assert month["planned_savings"] == "200.00"
        assert month["free"] == "1435.02"
        assert month["planned_total"] == "700.00"
        assert month["not_planned"] == "735.02"
        assert month["spent"] == "90.00"
        assert month["lines"] == [
            {"envelope_id": groceries, "name": "Courses", "planned": "300.00", "spent": "50.00", "left": "250.00",
             "left_per_day": "9.26"},  # 250 / 27 days
            {"envelope_id": None, "name": "Everything else", "planned": "400.00", "spent": "40.00", "left": "360.00",
             "left_per_day": "13.33"},
        ]
        assert (month["days_left"], month["month_elapsed"]) == (27, "0.1333")

        assert [(b["payee_name"], b["due"], b["amount"], b["done"], b["paid_on"]) for b in month["bills"]] == [
            ("FORFAIT MOBILE", "2026-11-02", "19.99", True, "2026-11-02"),
            ("LOYER", "2026-11-05", "780.00", False, None),
            ("STREAMFLIX", "2026-11-12", "14.99", False, None),
        ]
        assert [(s["due"], s["amount"], s["done"]) for s in month["savings"]] == [("2026-11-03", "200.00", True)]
        assert [(i["payee_name"], i["due"], i["done"]) for i in month["income"]] == [("SALAIRE", "2026-11-28", False)]

    def test_changing_a_planned_amount_moves_the_table_the_rest_and_left_to_spend(self, household):
        client, groceries = household
        month = client.put("/budget/months/2026-11/lines", json={"lines": [{"envelope_id": groceries, "planned": "350"}]}).json()

        assert _lines(month)["Courses"] == ("350.00", "50.00", "300.00")
        assert month["not_planned"] == "685.02"
        assert client.get("/budget/left-to-spend").json()["budget_total"] == "750.00"
        # The current month's plan is the envelope's target.
        assert client.get("/envelopes").json()[0]["target_amount"] == "350.00"

    def test_the_envelope_target_is_the_current_months_plan(self, household):
        client, groceries = household
        client.patch(f"/envelopes/{groceries}", json={"target_amount": "320"})
        client.put("/budget/settings", json={"everything_else_monthly": "420.00"})

        month = client.get("/budget/months/2026-11").json()
        assert (_lines(month)["Courses"][0], _lines(month)["Everything else"][0]) == ("320.00", "420.00")

    def test_a_new_month_starts_from_the_previous_months_plan(self, household):
        client, groceries = household
        december = client.get("/budget/months/2026-12").json()
        assert (december["timing"], december["editable"]) == ("future", True)
        assert {name: planned for name, (planned, _, _) in _lines(december).items()} == {
            "Courses": "300.00", "Everything else": "400.00",
        }
        assert (december["days_left"], december["month_elapsed"]) == (31, "0.0000")

        # Planning December ahead leaves November (and the envelope's target) alone...
        client.put("/budget/months/2026-12/lines", json={"lines": [{"envelope_id": groceries, "planned": "450"}]})
        assert _lines(client.get("/budget/months/2026-11").json())["Courses"][0] == "300.00"
        assert client.get("/envelopes").json()[0]["target_amount"] == "300.00"
        # ...and January follows December.
        january = client.get("/budget/months/2027-01").json()
        assert _lines(january)["Courses"][0] == "450.00"
        assert january["editable"] is False

    def test_past_months_are_read_only_and_show_planned_against_actual(self, household):
        client, groceries = household
        october = client.get("/budget/months/2026-10").json()
        assert (october["timing"], october["editable"], october["days_left"]) == ("past", False, 0)
        assert all(line["left_per_day"] is None for line in october["lines"])
        assert [(b["payee_name"], b["done"]) for b in october["bills"]] == [
            ("FORFAIT MOBILE", True), ("LOYER", True), ("STREAMFLIX", True),
        ]
        assert october["expected_income"] == "2450.00"

        for request in (
            lambda: client.put("/budget/months/2026-10/lines", json={"lines": [{"envelope_id": groceries, "planned": "1"}]}),
            lambda: client.post("/budget/months/2026-10/copy-previous"),
            lambda: client.post("/budget/months/2026-10/use-last-spending"),
            lambda: client.post("/budget/months/2027-01/rest-to-everything-else"),
        ):
            assert request().status_code == 422

    def test_rest_to_everything_else(self, household):
        client, _ = household
        month = client.post("/budget/months/2026-11/rest-to-everything-else").json()
        assert _lines(month)["Everything else"][0] == "1135.02"  # 400 + 735.02
        assert month["not_planned"] == "0.00"
        assert client.post("/budget/months/2026-11/rest-to-everything-else").status_code == 422

    def test_copy_last_month_and_use_last_months_spending(self, household):
        client, groceries = household
        client.put("/budget/months/2026-12/lines", json={"lines": [
            {"envelope_id": groceries, "planned": "999"}, {"envelope_id": None, "planned": None},
        ]})
        december = client.post("/budget/months/2026-12/copy-previous").json()
        assert {name: planned for name, (planned, _, _) in _lines(december).items()} == {
            "Courses": "300.00", "Everything else": "400.00",
        }

        december = client.post("/budget/months/2026-12/use-last-spending").json()
        assert {name: planned for name, (planned, _, _) in _lines(december).items()} == {
            "Courses": "50.00", "Everything else": "40.00",
        }

    def test_an_envelope_needs_a_planned_amount_and_everything_else_can_be_unbudgeted(self, household):
        client, groceries = household
        assert client.put(
            "/budget/months/2026-11/lines", json={"lines": [{"envelope_id": groceries, "planned": None}]}
        ).status_code == 422
        month = client.put("/budget/months/2026-11/lines", json={"lines": [{"envelope_id": None, "planned": None}]}).json()
        assert _lines(month)["Everything else"][0] is None
        assert [line["name"] for line in client.get("/budget/left-to-spend").json()["lines"]] == ["Courses"]

    @pytest.mark.parametrize("month", ["2026-13", "2026-1", "nope"])
    def test_a_month_is_yyyy_mm(self, user, month):
        assert user.get(f"/budget/months/{month}").status_code == 422

    def test_deleting_an_envelope_takes_its_plans_along(self, household):
        client, groceries = household
        client.put("/budget/months/2026-12/lines", json={"lines": [{"envelope_id": groceries, "planned": "450"}]})
        assert client.delete(f"/envelopes/{groceries}").status_code == 204
        assert [line["name"] for line in client.get("/budget/months/2026-12").json()["lines"]] == ["Everything else"]


class TestOwnership:
    def test_another_owners_plan_is_out_of_reach(self, api, household):
        _, groceries = household
        api.act_as(api.create_user("bob"))
        bob = api.http
        month = bob.get("/budget/months/2026-11").json()
        assert [(line["name"], line["planned"]) for line in month["lines"]] == [("Everything else", None)]
        assert (month["expected_income"], month["bills"], month["savings"]) == ("0", [], [])
        assert bob.put(
            "/budget/months/2026-11/lines", json={"lines": [{"envelope_id": groceries, "planned": "1"}]}
        ).status_code == 404


def test_free_amount_is_income_minus_bills_minus_savings():
    """The summary's arithmetic, on its own."""
    from app.modules.budget.services.budget_month import BudgetLine, BudgetMonth
    from app.modules.cashflow.models.recurring import RecurringKind
    from app.modules.cashflow.services.month_schedule import ScheduledPayment

    def paid(kind, amount, savings=False):
        return ScheduledPayment(1, "x", kind, savings, TODAY, Decimal(amount), None)

    plan = BudgetMonth(
        month=date(2026, 11, 1), today=TODAY, currency="EUR",
        lines=[BudgetLine(1, "a", Decimal(500), Decimal(0)), BudgetLine(None, "b", None, Decimal(0))],
        scheduled=[paid(RecurringKind.INCOME, "2000"), paid(RecurringKind.EXPENSE, "900"),
                   paid(RecurringKind.EXPENSE, "300", savings=True)],
    )
    assert (plan.free, plan.planned_total, plan.not_planned) == (Decimal(800), Decimal(500), Decimal(300))
