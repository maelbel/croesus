"""Splitting a transaction across categories: its parts add up to its amount, and totals by
category, envelopes and day-to-day spending count the parts."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.modules.cashflow.models import Transaction, TransactionSplit
from app.modules.cashflow.services.spending import day_to_day_spending

# The envelopes' month is UTC's (see linked_envelopes.month_bounds).
TODAY = datetime.now(UTC).date()


@pytest.fixture
def user(api):
    return api.act_as(api.create_user("alice"))


def _account(client) -> int:
    return client.post("/accounts", json={"name": "Compte courant", "type": "checking"}).json()["id"]


def _categories(client) -> dict[str, int]:
    return {c["key"] or c["name"]: c["id"] for c in client.get("/cashflow/categories").json()}


def _tx(client, account: int, amount: str, label: str = "CB SUPERMARCHE DU COIN", day: date = TODAY) -> dict:
    response = client.post(
        "/cashflow/transactions", json={"account_id": account, "date": day.isoformat(), "amount": amount, "label": label}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _split(client, transaction_id: int, *parts: tuple[int | None, str]):
    return client.put(
        f"/cashflow/transactions/{transaction_id}/split",
        json={"parts": [{"category_id": category, "amount": amount} for category, amount in parts]},
    )


def _listed(client, transaction_id: int) -> dict:
    return next(t for t in client.get("/cashflow/transactions").json() if t["id"] == transaction_id)


@pytest.fixture
def shopping(user):
    """A €120.00 supermarket receipt: €90.00 of groceries and €30.00 of household goods."""
    categories = _categories(user)
    tx = _tx(user, _account(user), "-120.00")
    return user, tx, categories["food.groceries"], categories["shopping.home"]


class TestSplitting:
    def test_parts_add_up_and_the_largest_gives_the_category(self, shopping):
        client, tx, groceries, home = shopping

        response = _split(client, tx["id"], (home, "-30.00"), (groceries, "-90.00"))

        assert response.status_code == 200, response.text
        split = response.json()
        assert split["splits"] == [{"category_id": groceries, "amount": "-90.00"}, {"category_id": home, "amount": "-30.00"}]
        assert (split["category_id"], split["category_source"]) == (groceries, "manual")
        assert _listed(client, tx["id"])["splits"] == split["splits"]

    @pytest.mark.parametrize(
        ("parts", "status"),
        [
            ([("groceries", "-120.00")], 422),  # one part
            ([("groceries", "-90.00"), ("home", "-20.00")], 422),  # adds up to -110.00
            ([("groceries", "-130.00"), ("home", "10.00")], 422),  # a part on the other side of zero
            ([("groceries", "-120.00"), ("home", "0.00")], 422),  # a zero part
            ([("groceries", "-90.00"), (99999, "-30.00")], 404),  # not a category of hers
        ],
    )
    def test_refuses_parts_that_dont_describe_it(self, shopping, parts, status):
        client, tx, groceries, home = shopping
        ids = {"groceries": groceries, "home": home}
        response = _split(client, tx["id"], *[(ids.get(c, c), amount) for c, amount in parts])
        assert response.status_code == status
        assert _listed(client, tx["id"])["splits"] == []

    def test_an_uncategorized_part_is_allowed(self, shopping):
        client, tx, groceries, _ = shopping
        assert _split(client, tx["id"], (groceries, "-90.00"), (None, "-30.00")).status_code == 200

    def test_another_owners_transaction_is_refused(self, api, shopping):
        _, tx, groceries, home = shopping
        bob = api.act_as(api.create_user("bob"))
        assert _split(bob, tx["id"], (groceries, "-90.00"), (home, "-30.00")).status_code == 404
        assert bob.delete(f"/cashflow/transactions/{tx['id']}/split").status_code == 404


class TestWhatEndsASplit:
    def test_undoing_keeps_the_largest_parts_category(self, shopping):
        client, tx, groceries, home = shopping
        _split(client, tx["id"], (groceries, "-90.00"), (home, "-30.00"))

        assert client.delete(f"/cashflow/transactions/{tx['id']}/split").status_code == 204

        listed = _listed(client, tx["id"])
        assert (listed["splits"], listed["category_id"]) == ([], groceries)

    def test_a_new_amount_or_one_category_for_the_whole_ends_it(self, shopping):
        client, tx, groceries, home = shopping
        _split(client, tx["id"], (groceries, "-90.00"), (home, "-30.00"))
        client.patch(f"/cashflow/transactions/{tx['id']}", json={"amount": "-125.00"})
        assert _listed(client, tx["id"])["splits"] == []

        _split(client, tx["id"], (groceries, "-95.00"), (home, "-30.00"))
        client.patch(f"/cashflow/transactions/{tx['id']}", json={"category_id": home})
        assert _listed(client, tx["id"])["splits"] == []

        _split(client, tx["id"], (groceries, "-95.00"), (home, "-30.00"))
        client.post("/cashflow/transactions/categorize", json={"transaction_ids": [tx["id"]], "category_id": home})
        assert _listed(client, tx["id"])["splits"] == []

    def test_a_note_keeps_it(self, shopping):
        client, tx, groceries, home = shopping
        _split(client, tx["id"], (groceries, "-90.00"), (home, "-30.00"))
        client.patch(f"/cashflow/transactions/{tx['id']}", json={"note": "Weekly shop"})
        assert len(_listed(client, tx["id"])["splits"]) == 2

    def test_rules_never_touch_it(self, shopping):
        client, tx, groceries, home = shopping
        _split(client, tx["id"], (groceries, "-90.00"), (home, "-30.00"))
        client.post("/cashflow/rules", json={"label_operator": "contains", "label_value": "SUPERMARCHE", "category_id": home})

        client.post("/cashflow/rules/apply")

        listed = _listed(client, tx["id"])
        assert (listed["category_id"], len(listed["splits"])) == (groceries, 2)

    def test_a_deleted_category_leaves_its_part_uncategorized(self, shopping):
        client, tx, groceries, home = shopping
        _split(client, tx["id"], (groceries, "-90.00"), (home, "-30.00"))

        client.delete(f"/cashflow/categories/{home}")

        assert _listed(client, tx["id"])["splits"] == [
            {"category_id": groceries, "amount": "-90.00"},
            {"category_id": None, "amount": "-30.00"},
        ]

    def test_deleting_the_transaction_takes_its_parts(self, api, shopping):
        client, tx, groceries, home = shopping
        _split(client, tx["id"], (groceries, "-90.00"), (home, "-30.00"))
        client.delete(f"/cashflow/transactions/{tx['id']}")
        with api.session_factory() as db:
            assert db.query(TransactionSplit).count() == 0


class TestTotalsUseTheParts:
    def test_envelopes_count_only_their_categories_parts(self, shopping):
        client, tx, groceries, home = shopping
        envelope = client.post(
            "/envelopes", json={"name": "Courses", "target_amount": "400.00", "category_ids": [groceries]}
        ).json()
        _split(client, tx["id"], (groceries, "-90.00"), (home, "-30.00"))

        found = next(e for e in client.get("/envelopes").json() if e["id"] == envelope["id"])

        assert Decimal(found["spent_this_month"]) == Decimal("90.00")
        assert Decimal(found["current_amount"]) == Decimal("310.00")
        assert [t["id"] for t in client.get(f"/envelopes/{envelope['id']}/transactions").json()] == [tx["id"]]

    def test_spending_by_category_counts_each_part(self, shopping):
        client, tx, groceries, home = shopping
        _split(client, tx["id"], (groceries, "-90.00"), (home, "-30.00"))
        categories = {c["id"]: c for c in client.get("/cashflow/categories").json()}

        lines = client.get("/cashflow/stats/categories").json()["categories"]

        by_key = {categories[line["category_id"]]["key"]: Decimal(line["amount"]) for line in lines}
        assert by_key == {"food": Decimal("90.00"), "shopping": Decimal("30.00")}

    def test_day_to_day_spending_outside_envelopes_counts_the_other_parts(self, api, shopping):
        client, tx, groceries, home = shopping
        _split(client, tx["id"], (groceries, "-90.00"), (home, "-30.00"))
        user_id = tx_owner(api, tx)
        start, end = TODAY.replace(day=1), TODAY + timedelta(days=1)

        with api.session_factory() as db:
            assert day_to_day_spending(db, user_id, start, end, None, {groceries}) == Decimal("30.00")
            assert day_to_day_spending(db, user_id, start, end, None, {home}) == Decimal("90.00")
            assert day_to_day_spending(db, user_id, start, end) == Decimal("120.00")

    def test_deleting_the_account_takes_its_parts(self, api, shopping):
        client, tx, groceries, home = shopping
        _split(client, tx["id"], (groceries, "-90.00"), (home, "-30.00"))
        client.delete(f"/accounts/{tx['account_id']}")
        with api.session_factory() as db:
            assert db.query(TransactionSplit).count() == 0


def tx_owner(api, tx: dict) -> int:
    """The id of the user who owns a transaction."""
    with api.session_factory() as db:
        return db.get(Transaction, tx["id"]).user_id
