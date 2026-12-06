"""What the Payees screen shows about each payee, and its duplicate suggestions."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.modules.cashflow.models import KeptSeparatePayees
from app.modules.cashflow.services.payee_names import label_pattern, name_words
from app.modules.cashflow.services.recurring import today

TODAY = today()


@pytest.fixture
def user(api):
    return api.act_as(api.create_user("alice"))


def _account(client) -> int:
    return client.post("/accounts", json={"name": "Compte courant", "type": "checking"}).json()["id"]


def _tx(client, account: int, amount: str, label: str, day=TODAY) -> dict:
    response = client.post(
        "/cashflow/transactions", json={"account_id": account, "date": day.isoformat(), "amount": amount, "label": label}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _categories(client) -> dict[str, int]:
    return {c["key"] or c["name"]: c["id"] for c in client.get("/cashflow/categories").json()}


def _payees(client) -> dict[str, dict]:
    return {p["name"]: p for p in client.get("/cashflow/payees").json()}


class TestLabels:
    @pytest.mark.parametrize(
        ("label", "shown"),
        [
            ("CB SUPERMARCHE DU COIN 02/11 PARIS 4970XXXX1234", "CB SUPERMARCHE DU COIN PARIS"),
            ("PRLV SEPA CREDIT AUTO ECH 10/2026", "PRLV SEPA CREDIT AUTO ECH"),
            ("CB CARREFOUR MARKET 25/11 CARTE 4970XXXX1234", "CB CARREFOUR MARKET"),
        ],
    )
    def test_shown_without_what_changes_each_time(self, label, shown):
        assert label_pattern(label) == shown

    def test_names_compare_on_their_words(self):
        assert name_words("Supermarché du Coin") == {"supermarche", "coin"}
        assert name_words("SUPERMARCHE COIN PARIS") >= name_words("SUPERMARCHE DU COIN")


class TestOverview:
    def test_counts_totals_labels_and_main_category(self, user):
        account = _account(user)
        groceries = _categories(user)["food.groceries"]
        for day in (2, 9, 16):
            _tx(user, account, "-10.00", f"CB SUPERMARCHE DU COIN {day:02d}/11", TODAY - timedelta(days=day))
        old = _tx(user, account, "-99.00", "CB SUPERMARCHE DU COIN 01/01", TODAY - timedelta(days=400))
        user.post("/cashflow/transactions/categorize", json={"transaction_ids": [old["id"]], "category_id": groceries})

        payee = _payees(user)["SUPERMARCHE DU COIN"]

        assert payee["transaction_count"] == 4
        assert Decimal(payee["total"]) == Decimal("-129.00")
        assert Decimal(payee["six_month_total"]) == Decimal("-30.00")  # the one from last year left out
        assert payee["labels"] == ["CB SUPERMARCHE DU COIN"]
        assert payee["top_category_id"] == groceries

    def test_its_rule_gives_the_default_category(self, user):
        account = _account(user)
        categories = _categories(user)
        _tx(user, account, "-10.00", "CB SUPERMARCHE DU COIN 02/11")
        _tx(user, account, "-12.00", "CB BOULANGERIE MARTIN 02/11")
        rule = user.post(
            "/cashflow/rules",
            json={"label_operator": "contains", "label_value": "SUPERMARCHE", "category_id": categories["food.groceries"]},
        ).json()

        payees = _payees(user)

        assert (payees["SUPERMARCHE DU COIN"]["rule_id"], payees["SUPERMARCHE DU COIN"]["default_category_id"]) == (
            rule["id"],
            categories["food.groceries"],
        )
        assert (payees["BOULANGERIE MARTIN"]["rule_id"], payees["BOULANGERIE MARTIN"]["default_category_id"]) == (None, None)

    def test_a_rule_setting_the_payee_wins(self, user):
        account = _account(user)
        categories = _categories(user)
        _tx(user, account, "-10.00", "CB SUPERMARCHE DU COIN 02/11")
        coin = _payees(user)["SUPERMARCHE DU COIN"]
        user.post(
            "/cashflow/rules",
            json={"label_operator": "contains", "label_value": "CB", "category_id": categories["shopping"]},
        )
        own = user.post(
            "/cashflow/rules",
            json={
                "label_operator": "contains",
                "label_value": "COIN",
                "category_id": categories["food.groceries"],
                "payee_id": coin["id"],
            },
        ).json()

        assert _payees(user)["SUPERMARCHE DU COIN"]["rule_id"] == own["id"]

    def test_the_detail_has_the_same_fields(self, user):
        account = _account(user)
        _tx(user, account, "-10.00", "CB SUPERMARCHE DU COIN 02/11")
        listed = _payees(user)["SUPERMARCHE DU COIN"]

        detail = user.get(f"/cashflow/payees/{listed['id']}").json()

        assert {key: detail[key] for key in listed} == listed
        assert detail["monthly"]


@pytest.fixture
def coin(user):
    """Supermarché du Coin with 3 transactions, and the same shop under another label once."""
    account = _account(user)
    for day in (2, 9, 16):
        _tx(user, account, "-10.00", f"CB SUPERMARCHE DU COIN {day:02d}/11")
    _tx(user, account, "-5.00", "CB SUPERMARCHE COIN PARIS 03/11")
    _tx(user, account, "-8.00", "CB CARREFOUR MARKET 03/11")
    _tx(user, account, "-8.00", "CB CARREFOUR CITY 04/11")
    payees = _payees(user)
    return user, payees["SUPERMARCHE DU COIN"], payees["SUPERMARCHE COIN PARIS"]


class TestDuplicates:
    def test_suggests_merging_the_smaller_into_the_larger(self, coin):
        client, main, other = coin

        assert client.get("/cashflow/payees/duplicates").json() == [
            {
                "payee": {"id": other["id"], "name": "SUPERMARCHE COIN PARIS"},
                "label": "CB SUPERMARCHE COIN PARIS",
                "transaction_count": 1,
                "into": {"id": main["id"], "name": "SUPERMARCHE DU COIN"},
            }
        ]  # Carrefour Market and Carrefour City: neither name holds the other's words

    def test_a_pair_kept_separate_is_never_suggested_again(self, api, coin):
        client, main, other = coin
        pair = {"payee_id": other["id"], "other_payee_id": main["id"]}

        assert client.post("/cashflow/payees/duplicates/keep-separate", json=pair).status_code == 204
        assert client.post("/cashflow/payees/duplicates/keep-separate", json=pair).status_code == 204  # once is enough

        assert client.get("/cashflow/payees/duplicates").json() == []
        with api.session_factory() as db:
            assert db.query(KeptSeparatePayees).count() == 1

    def test_merging_follows_the_suggestion_and_forgets_its_pairs(self, api, coin):
        client, main, other = coin
        client.post("/cashflow/payees/duplicates/keep-separate", json={"payee_id": other["id"], "other_payee_id": main["id"]})

        client.post(f"/cashflow/payees/{other['id']}/merge", json={"into_payee_id": main["id"]})

        merged = _payees(client)["SUPERMARCHE DU COIN"]
        assert merged["transaction_count"] == 4
        assert set(merged["labels"]) == {"CB SUPERMARCHE DU COIN", "CB SUPERMARCHE COIN PARIS"}
        with api.session_factory() as db:
            assert db.query(KeptSeparatePayees).count() == 0

    def test_refuses_a_pair_of_one_or_someone_elses(self, api, coin):
        client, main, other = coin
        same = {"payee_id": main["id"], "other_payee_id": main["id"]}
        assert client.post("/cashflow/payees/duplicates/keep-separate", json=same).status_code == 422
        bob = api.act_as(api.create_user("bob"))
        assert bob.get("/cashflow/payees/duplicates").json() == []
        pair = {"payee_id": other["id"], "other_payee_id": main["id"]}
        assert bob.post("/cashflow/payees/duplicates/keep-separate", json=pair).status_code == 404
