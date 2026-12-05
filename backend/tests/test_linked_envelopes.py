"""Envelopes filled by categories: what's left of the monthly target, following the ledger."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.modules.budget.services.linked_envelopes import month_bounds


@pytest.fixture
def user(api):
    return api.act_as(api.create_user("alice"))


@pytest.fixture
def setup(user):
    categories = {c["key"]: c["id"] for c in user.get("/cashflow/categories").json()}
    account = user.post("/accounts", json={"name": "Compte", "type": "checking"}).json()["id"]
    return user, categories, account


TODAY = datetime.now(UTC).date()
LAST_MONTH = TODAY.replace(day=1) - timedelta(days=1)


def _spend(client, account: int, category_id: int | None, amount: str, day: date = TODAY, label: str = "CB") -> dict:
    response = client.post(
        "/cashflow/transactions",
        json={"account_id": account, "date": day.isoformat(), "amount": amount, "label": label, "category_id": category_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _envelope(client, **fields) -> dict:
    response = client.post("/envelopes", json={"name": "Courses", **fields})
    assert response.status_code == 201, response.text
    return response.json()


def _get(client, envelope_id: int) -> dict:
    return next(e for e in client.get("/envelopes").json() if e["id"] == envelope_id)


class TestLinkedEnvelope:
    def test_amount_is_target_minus_this_months_spending(self, setup):
        client, categories, account = setup
        envelope = _envelope(client, target_amount="400", category_ids=[categories["food.groceries"]])
        _spend(client, account, categories["food.groceries"], "-64.00")
        _spend(client, account, categories["food.groceries"], "-36.00")
        _spend(client, account, categories["food.restaurants"], "-50.00")  # another category
        _spend(client, account, categories["food.groceries"], "-999.00", day=LAST_MONTH)  # last month

        found = _get(client, envelope["id"])

        assert (found["linked"], found["category_ids"]) == (True, [categories["food.groceries"]])
        assert (Decimal(found["spent_this_month"]), Decimal(found["current_amount"])) == (Decimal("100.00"), Decimal("300.00"))

    def test_a_parent_category_includes_its_subcategories_and_refunds_count_back(self, setup):
        client, categories, account = setup
        envelope = _envelope(client, target_amount="500", category_ids=[categories["food"]])
        _spend(client, account, categories["food.groceries"], "-120.00")
        _spend(client, account, categories["food.restaurants"], "-80.00")
        _spend(client, account, categories["food.groceries"], "20.00")  # refund

        assert Decimal(_get(client, envelope["id"])["current_amount"]) == Decimal("320.00")

    def test_follows_edits_deletes_and_recategorizing(self, setup):
        client, categories, account = setup
        envelope = _envelope(client, target_amount="400", category_ids=[categories["food.groceries"]])
        spent = _spend(client, account, categories["food.groceries"], "-100.00")
        amount = lambda: Decimal(_get(client, envelope["id"])["current_amount"])

        client.patch(f"/cashflow/transactions/{spent['id']}", json={"amount": "-150.00"})
        assert amount() == Decimal("250.00")

        client.patch(f"/cashflow/transactions/{spent['id']}", json={"category_id": categories["leisure"]})
        assert amount() == Decimal("400.00")

        client.post("/cashflow/transactions/categorize", json={"transaction_ids": [spent["id"]], "category_id": categories["food.groceries"]})
        assert amount() == Decimal("250.00")

        client.delete(f"/cashflow/transactions/{spent['id']}")
        assert amount() == Decimal("400.00")

    def test_rule_categorized_imports_fill_it_too(self, setup):
        client, categories, account = setup
        envelope = _envelope(client, target_amount="200", category_ids=[categories["food.groceries"]])
        client.post("/cashflow/rules", json={"label_operator": "contains", "label_value": "SUPERMARCHÉ", "category_id": categories["food.groceries"]})
        _spend(client, account, None, "-64.00", label="CB SUPERMARCHÉ")
        client.post("/cashflow/rules/apply")

        assert Decimal(_get(client, envelope["id"])["current_amount"]) == Decimal("136.00")

    def test_overspending_goes_negative(self, setup):
        client, categories, account = setup
        envelope = _envelope(client, target_amount="50", category_ids=[categories["leisure"]])
        _spend(client, account, categories["leisure"], "-80.00")

        assert Decimal(_get(client, envelope["id"])["current_amount"]) == Decimal("-30.00")

    def test_linking_needs_a_target_and_the_amount_is_not_typed(self, setup):
        client, categories, _ = setup
        response = client.post("/envelopes", json={"name": "No target", "category_ids": [categories["food"]]})
        assert response.status_code == 422
        assert response.json()["detail"] == "An envelope filled by categories needs a monthly target."

        response = client.post("/envelopes", json={"name": "Typed", "target_amount": "10", "current_amount": "5", "category_ids": [categories["food"]]})
        assert response.status_code == 422

        envelope = _envelope(client, target_amount="100", category_ids=[categories["food"]])
        assert client.patch(f"/envelopes/{envelope['id']}", json={"current_amount": "40"}).status_code == 422
        assert client.patch(f"/envelopes/{envelope['id']}", json={"target_amount": None}).status_code == 422

    def test_unlinking_returns_to_the_typed_amount(self, setup):
        client, categories, account = setup
        envelope = _envelope(client, current_amount="75")
        client.patch(f"/envelopes/{envelope['id']}", json={"target_amount": "300", "category_ids": [categories["food"]]})
        _spend(client, account, categories["food.groceries"], "-100.00")
        assert Decimal(_get(client, envelope["id"])["current_amount"]) == Decimal("200.00")

        unlinked = client.patch(f"/envelopes/{envelope['id']}", json={"category_ids": []}).json()

        assert (unlinked["linked"], Decimal(unlinked["current_amount"]), unlinked["spent_this_month"]) == (False, Decimal("75.00"), None)

    def test_deleting_a_category_unlinks_it(self, setup):
        client, categories, _ = setup
        envelope = _envelope(client, target_amount="100", category_ids=[categories["food.groceries"], categories["leisure"]])

        client.delete(f"/cashflow/categories/{categories['leisure']}")

        assert _get(client, envelope["id"])["category_ids"] == [categories["food.groceries"]]

    def test_another_owners_categories_cant_be_linked(self, api):
        alice, bob = api.create_user("alice"), api.create_user("bob")
        alice_food = next(c["id"] for c in api.act_as(alice).get("/cashflow/categories").json() if c["key"] == "food")

        response = api.act_as(bob).post("/envelopes", json={"name": "x", "target_amount": "10", "category_ids": [alice_food]})

        assert response.status_code == 404


class TestManualEnvelopesUnchanged:
    def test_typed_amounts_behave_as_before(self, user):
        envelope = _envelope(user, target_amount="500", current_amount="120")
        assert (envelope["linked"], envelope["category_ids"], envelope["spent_this_month"]) == (False, [], None)
        assert Decimal(envelope["current_amount"]) == Decimal("120.00")

        updated = user.patch(f"/envelopes/{envelope['id']}", json={"current_amount": "180", "name": "Vacances"}).json()
        assert (updated["name"], Decimal(updated["current_amount"])) == ("Vacances", Decimal("180.00"))

        no_target = _envelope(user, name="Sans objectif")
        assert (no_target["target_amount"], Decimal(no_target["current_amount"])) == (None, Decimal(0))
        assert user.post("/envelopes", json={"name": "neg", "current_amount": "-1"}).status_code == 422

        assert user.delete(f"/envelopes/{envelope['id']}").status_code == 204
        assert [e["name"] for e in user.get("/envelopes").json()] == ["Sans objectif"]


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 3, 15), (date(2026, 3, 1), date(2026, 4, 1))),
        (date(2026, 12, 31), (date(2026, 12, 1), date(2027, 1, 1))),
        (date(2026, 1, 1), (date(2026, 1, 1), date(2026, 2, 1))),
    ],
)
def test_month_bounds(today, expected):
    assert month_bounds(today) == expected
