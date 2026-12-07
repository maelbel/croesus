"""Categories, rules and categorizing transactions through the API."""

from pathlib import Path

import pytest

from app.modules.cashflow.services.categories import DEFAULT_CATEGORIES

BANK_A = Path(__file__).parent / "fixtures" / "ofx" / "bank_a_ofx1_cp1252.ofx"  # CB CAFÉ, PRLV ÉLECTRICITÉ, VIR SALAIRE, CB BOULANGERIE


@pytest.fixture
def user(api):
    return api.act_as(api.create_user("alice"))


def _account(client, type_="checking") -> int:
    return client.post("/accounts", json={"name": "Compte", "type": type_}).json()["id"]


def _categories(client) -> dict[str, dict]:
    return {c["key"] or c["name"]: c for c in client.get("/cashflow/categories").json()}


def _import(client, account_id: int):
    return client.post(
        "/cashflow/imports", data={"account_id": str(account_id)}, files={"file": ("a.ofx", BANK_A.read_bytes())}
    )


def _by_label(client) -> dict[str, dict]:
    return {t["label_clean"]: t for t in client.get("/cashflow/transactions").json()}


def _rule(client, value: str, category_id: int, operator="contains", **extra) -> dict:
    response = client.post(
        "/cashflow/rules",
        json={"label_operator": operator, "label_value": value, "category_id": category_id, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


class TestCategories:
    def test_a_new_user_gets_the_default_set_once(self, user):
        categories = user.get("/cashflow/categories").json()

        parents = [c for c in categories if c["parent_id"] is None]
        assert [p["key"] for p in parents] == list(DEFAULT_CATEGORIES)
        assert len(categories) == len(DEFAULT_CATEGORIES) + sum(len(c) for c in DEFAULT_CATEGORIES.values())
        food = next(c for c in categories if c["key"] == "food")
        groceries = next(c for c in categories if c["key"] == "food.groceries")
        assert groceries["parent_id"] == food["id"]
        assert all(c["name"] is None for c in categories)  # translated by the frontend
        assert len(user.get("/cashflow/categories").json()) == len(categories)

    def test_children_follow_their_parent(self, user):
        keys = [c["key"] for c in user.get("/cashflow/categories").json()]
        assert keys[: keys.index("housing")] == ["income", "income.salary", "income.benefits", "income.refunds", "income.other_income"]

    def test_create_rename_and_move(self, user):
        food = _categories(user)["food"]
        created = user.post("/cashflow/categories", json={"name": "Bio", "parent_id": food["id"]}).json()
        assert created["parent_id"] == food["id"]

        renamed = user.patch(f"/cashflow/categories/{food['id']}", json={"name": "Alimentation"}).json()
        assert (renamed["key"], renamed["name"]) == ("food", "Alimentation")

        moved = user.patch(f"/cashflow/categories/{created['id']}", json={"parent_id": None}).json()
        assert moved["parent_id"] is None

    def test_two_levels_only(self, user):
        categories = _categories(user)
        groceries = categories["food.groceries"]

        response = user.post("/cashflow/categories", json={"name": "Too deep", "parent_id": groceries["id"]})
        assert response.status_code == 422
        assert "two levels" in response.json()["detail"]

        response = user.patch(f"/cashflow/categories/{categories['food']['id']}", json={"parent_id": categories["housing"]["id"]})
        assert response.status_code == 422
        assert "subcategories" in response.json()["detail"]

    def test_deleting_a_parent_takes_its_children_and_uncategorizes(self, user):
        categories = _categories(user)
        account = _account(user)
        _rule(user, "BOULANGERIE", categories["food.groceries"]["id"])
        _import(user, account)
        assert _by_label(user)["CB BOULANGERIE"]["category_id"] == categories["food.groceries"]["id"]

        assert user.delete(f"/cashflow/categories/{categories['food']['id']}").status_code == 204

        remaining = _categories(user)
        assert "food" not in remaining and "food.groceries" not in remaining
        assert _by_label(user)["CB BOULANGERIE"]["category_id"] is None
        assert user.get("/cashflow/rules").json() == []


class TestManualCategorizing:
    def test_setting_a_category_by_hand_marks_it_manual(self, user):
        groceries = _categories(user)["food.groceries"]
        account = _account(user)
        created = user.post(
            "/cashflow/transactions",
            json={"account_id": account, "date": "2026-04-01", "amount": "-8.40", "label": "MARCHÉ", "category_id": groceries["id"]},
        ).json()
        assert (created["category_id"], created["category_source"]) == (groceries["id"], "manual")

        cleared = user.patch(f"/cashflow/transactions/{created['id']}", json={"category_id": None}).json()
        assert (cleared["category_id"], cleared["category_source"]) == (None, None)

    def test_bulk_categorize_for_the_inbox(self, user):
        groceries = _categories(user)["food.groceries"]
        account = _account(user)
        _import(user, account)
        inbox = user.get("/cashflow/transactions", params={"uncategorized": True}).json()
        assert len(inbox) == 4

        ids = [t["id"] for t in inbox[:2]]
        updated = user.post("/cashflow/transactions/categorize", json={"transaction_ids": ids, "category_id": groceries["id"]}).json()

        assert {t["category_source"] for t in updated} == {"manual"}
        assert len(user.get("/cashflow/transactions", params={"uncategorized": True}).json()) == 2
        assert len(user.get("/cashflow/transactions", params={"category_id": groceries["id"]}).json()) == 2

    def test_another_owners_category_or_transaction_is_refused(self, api):
        alice, bob = api.create_user("alice"), api.create_user("bob")
        alice_groceries = _categories(api.act_as(alice))["food.groceries"]
        client = api.act_as(bob)
        account = _account(client)
        _import(client, account)
        transaction = client.get("/cashflow/transactions").json()[0]

        assert client.patch(f"/cashflow/transactions/{transaction['id']}", json={"category_id": alice_groceries["id"]}).status_code == 404
        assert client.post("/cashflow/transactions/categorize", json={"transaction_ids": [transaction["id"]], "category_id": alice_groceries["id"]}).status_code == 404
        assert client.patch(f"/cashflow/categories/{alice_groceries['id']}", json={"name": "x"}).status_code == 404
        assert client.delete(f"/cashflow/categories/{alice_groceries['id']}").status_code == 404
        assert _rule_status(client, alice_groceries["id"]) == 404


def _rule_status(client, category_id: int) -> int:
    return client.post("/cashflow/rules", json={"label_operator": "contains", "label_value": "x", "category_id": category_id}).status_code


class TestRules:
    def test_rules_apply_on_import_first_match_wins(self, user):
        categories = _categories(user)
        _rule(user, "CB", categories["shopping"]["id"])
        _rule(user, "BOULANGERIE", categories["food.groceries"]["id"])  # never reached: CB matched first
        _rule(user, "VIR SALAIRE", categories["income.salary"]["id"], operator="starts_with")
        _rule(user, r"ÉLECTRICITÉ\s+&\s+GAZ", categories["housing.utilities"]["id"], operator="regex")
        account = _account(user)

        _import(user, account)

        found = {label: (t["category_id"], t["category_source"]) for label, t in _by_label(user).items()}
        assert found["CB BOULANGERIE"] == (categories["shopping"]["id"], "rule")
        assert found["VIR SALAIRE MARS"] == (categories["income.salary"]["id"], "rule")
        assert found["PRLV SEPA ÉLECTRICITÉ & GAZ ÉCHÉANCE N° 3"][0] == categories["housing.utilities"]["id"]

    def test_matching_is_case_and_space_insensitive(self, user):
        groceries = _categories(user)["food.groceries"]
        rule = _rule(user, "  cb   boulangerie ", groceries["id"])
        result = user.post("/cashflow/rules/test", json={"label": "CB BOULANGERIE 05/03"}).json()
        assert result == {"rule_id": rule["id"], "category_id": groceries["id"], "payee_id": None}

    def test_amount_range_and_account_conditions(self, user):
        categories = _categories(user)
        account = _account(user)
        other = _account(user)
        rule = _rule(user, "PRLV", categories["housing.rent"]["id"], amount_min="-1000", amount_max="-500", account_id=account)

        def test(label, amount, account_id):
            return user.post("/cashflow/rules/test", json={"label": label, "amount": amount, "account_id": account_id}).json()["rule_id"]

        assert test("PRLV LOYER", "-950.00", account) == rule["id"]
        assert test("PRLV LOYER", "-89.90", account) is None
        assert test("PRLV LOYER", "-950.00", other) is None

    def test_invalid_rules_are_refused(self, user):
        groceries = _categories(user)["food.groceries"]
        response = user.post("/cashflow/rules", json={"label_operator": "regex", "label_value": "(unclosed", "category_id": groceries["id"]})
        assert response.status_code == 422
        assert response.json()["detail"].startswith("Invalid regular expression")

        response = user.post(
            "/cashflow/rules",
            json={"label_operator": "contains", "label_value": "x", "category_id": groceries["id"], "amount_min": "10", "amount_max": "5"},
        )
        assert response.status_code == 422

    def test_reorder_changes_which_rule_wins(self, user):
        categories = _categories(user)
        broad = _rule(user, "CB", categories["shopping"]["id"])
        narrow = _rule(user, "BOULANGERIE", categories["food.groceries"]["id"])

        ordered = user.put("/cashflow/rules/order", json={"rule_ids": [narrow["id"], broad["id"]]}).json()

        assert [r["id"] for r in ordered] == [narrow["id"], broad["id"]]
        assert user.post("/cashflow/rules/test", json={"label": "CB BOULANGERIE"}).json()["rule_id"] == narrow["id"]
        assert user.put("/cashflow/rules/order", json={"rule_ids": [narrow["id"]]}).status_code == 422

    def test_apply_on_demand_never_touches_manual_choices(self, user):
        categories = _categories(user)
        account = _account(user)
        _import(user, account)
        cafe = _by_label(user)["CB CAFÉ DU MARCHÉ FACTURE CARTE DU 28/02"]
        user.patch(f"/cashflow/transactions/{cafe['id']}", json={"category_id": categories["food.restaurants"]["id"]})
        _rule(user, "CB", categories["shopping"]["id"])

        result = user.post("/cashflow/rules/apply").json()

        assert result == {"changed": 1}  # only CB BOULANGERIE
        found = _by_label(user)
        assert found["CB CAFÉ DU MARCHÉ FACTURE CARTE DU 28/02"]["category_id"] == categories["food.restaurants"]["id"]
        assert found["CB BOULANGERIE"]["category_id"] == categories["shopping"]["id"]

    def test_editing_or_disabling_a_rule_reapplies_to_its_own_choices(self, user):
        categories = _categories(user)
        account = _account(user)
        rule = _rule(user, "BOULANGERIE", categories["shopping"]["id"])
        _import(user, account)

        user.patch(f"/cashflow/rules/{rule['id']}", json={"category_id": categories["food.groceries"]["id"]})
        user.post("/cashflow/rules/apply")
        assert _by_label(user)["CB BOULANGERIE"]["category_id"] == categories["food.groceries"]["id"]

        user.patch(f"/cashflow/rules/{rule['id']}", json={"enabled": False})
        user.post("/cashflow/rules/apply")
        assert _by_label(user)["CB BOULANGERIE"]["category_id"] is None

    def test_deleting_an_account_removes_its_rules(self, user):
        groceries = _categories(user)["food.groceries"]
        account = _account(user)
        _rule(user, "x", groceries["id"], account_id=account)

        user.delete(f"/accounts/{account}")

        assert user.get("/cashflow/rules").json() == []


class TestRuleMatches:
    """"N matched" on each rule: the transactions it's the first match for."""

    def _matches(self, client) -> dict[int, int]:
        return {line["rule_id"]: line["matched"] for line in client.get("/cashflow/rules/matches").json()}

    def test_first_match_wins_and_every_rule_is_listed_in_order(self, user):
        categories = _categories(user)
        _import(user, _account(user))
        bakery = _rule(user, "BOULANGERIE", categories["food.groceries"]["id"])
        card = _rule(user, "CB", categories["shopping"]["id"])
        unused = _rule(user, "NOTHING LIKE IT", categories["shopping"]["id"])

        response = user.get("/cashflow/rules/matches").json()

        assert [line["rule_id"] for line in response] == [bakery["id"], card["id"], unused["id"]]
        # CB BOULANGERIE goes to the first rule; only CB CAFÉ is left for "CB".
        assert self._matches(user) == {bakery["id"]: 1, card["id"]: 1, unused["id"]: 0}

    def test_disabled_rules_and_categories_set_by_hand_count_nothing(self, user):
        categories = _categories(user)
        _import(user, _account(user))
        card = _rule(user, "CB", categories["shopping"]["id"])
        off = _rule(user, "SALAIRE", categories["income.salary"]["id"], enabled=False)
        cafe = _by_label(user)["CB CAFÉ DU MARCHÉ FACTURE CARTE DU 28/02"]
        user.patch(f"/cashflow/transactions/{cafe['id']}", json={"category_id": categories["food.restaurants"]["id"]})

        assert self._matches(user) == {card["id"]: 1, off["id"]: 0}

    def test_a_payee_rule_counts_the_transactions_it_names(self, user):
        _import(user, _account(user))
        payee_id = _by_label(user)["CB BOULANGERIE"]["payee_id"]
        rule = user.post(
            "/cashflow/rules", json={"label_operator": "contains", "label_value": "BOULANGERIE", "payee_id": payee_id}
        ).json()

        assert self._matches(user) == {rule["id"]: 1}

    def test_counts_follow_a_reorder_and_apply(self, user):
        categories = _categories(user)
        _import(user, _account(user))
        bakery = _rule(user, "BOULANGERIE", categories["food.groceries"]["id"])
        card = _rule(user, "CB", categories["shopping"]["id"])

        user.put("/cashflow/rules/order", json={"rule_ids": [card["id"], bakery["id"]]})
        user.post("/cashflow/rules/apply")

        assert self._matches(user) == {card["id"]: 2, bakery["id"]: 0}
        assert _by_label(user)["CB BOULANGERIE"]["category_id"] == categories["shopping"]["id"]


class TestRulePreview:
    """The count "Make it a rule?" shows: what Apply rules would change once the rule is added."""

    def _preview(self, client, value: str, category_id: int, **extra) -> int:
        response = client.post(
            "/cashflow/rules/preview",
            json={"label_operator": "contains", "label_value": value, "category_id": category_id, **extra},
        )
        assert response.status_code == 200, response.text
        return response.json()["changed"]

    def test_matches_what_apply_then_changes(self, user):
        categories = _categories(user)
        _import(user, _account(user))
        shopping = categories["shopping"]["id"]

        predicted = self._preview(user, "CB", shopping)
        assert user.get("/cashflow/rules").json() == []  # nothing saved

        _rule(user, "CB", shopping)
        assert predicted == 2  # CB CAFÉ and CB BOULANGERIE
        assert user.post("/cashflow/rules/apply").json() == {"changed": predicted}

    def test_rules_already_in_place_and_manual_choices_win(self, user):
        categories = _categories(user)
        _import(user, _account(user))
        _rule(user, "BOULANGERIE", categories["food.groceries"]["id"])
        user.post("/cashflow/rules/apply")
        cafe = _by_label(user)["CB CAFÉ DU MARCHÉ FACTURE CARTE DU 28/02"]
        user.patch(f"/cashflow/transactions/{cafe['id']}", json={"category_id": categories["food.restaurants"]["id"]})

        # CB BOULANGERIE keeps its earlier rule, CB CAFÉ its choice by hand: nothing left to sort.
        predicted = self._preview(user, "CB", categories["shopping"]["id"])
        _rule(user, "CB", categories["shopping"]["id"])
        assert predicted == 0
        assert user.post("/cashflow/rules/apply").json() == {"changed": 0}

    def test_leaves_out_the_transaction_it_is_made_from(self, user):
        categories = _categories(user)
        _import(user, _account(user))
        salary = _by_label(user)["VIR SALAIRE MARS"]

        assert self._preview(user, "SALAIRE", categories["income.salary"]["id"]) == 1
        assert self._preview(user, "SALAIRE", categories["income.salary"]["id"], exclude_transaction_id=salary["id"]) == 0

    def test_refuses_what_a_new_rule_would_refuse(self, user):
        categories = _categories(user)
        response = user.post(
            "/cashflow/rules/preview",
            json={"label_operator": "regex", "label_value": "(unclosed", "category_id": categories["shopping"]["id"]},
        )
        assert response.status_code == 422
        response = user.post("/cashflow/rules/preview", json={"label_operator": "contains", "label_value": "CB", "category_id": 99999})
        assert response.status_code == 404
