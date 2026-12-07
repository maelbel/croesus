"""The import review (#121): what saving will do to each row, rehearsed without saving anything."""

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
BANK_A = FIXTURES / "ofx" / "bank_a_ofx1_cp1252.ofx"
# CB CAFÉ -42.50 (1 Mar), PRLV ÉLECTRICITÉ -89.90 (2 Mar), VIR SALAIRE MARS +2150.00 (3 Mar),
# CB BOULANGERIE -12.30 (5 Mar)
CSV_FILE = FIXTURES / "csv" / "bank_e_fr_debit_credit.csv"
CSV_LAYOUT = {
    "delimiter": ";",
    "decimal_mark": ",",
    "date_format": "dd/mm/yyyy",
    "skip_rows": 3,
    "has_header": True,
    "date_column": 0,
    "label_columns": [1],
    "debit_column": 2,
    "credit_column": 3,
    "balance_column": 4,
}


@pytest.fixture
def user(api):
    return api.act_as(api.create_user("alice"))


def _account(client, name="Compte courant", type_="checking") -> int:
    return client.post("/accounts", json={"name": name, "type": type_}).json()["id"]


def _categories(client) -> dict[str, int]:
    return {c["key"]: c["id"] for c in client.get("/cashflow/categories").json()}


def _rule(client, value: str, **sets) -> dict:
    response = client.post("/cashflow/rules", json={"label_operator": "contains", "label_value": value, **sets})
    assert response.status_code == 201, response.text
    return response.json()


def _send(client, path: str, account_id: int, *, path_file: Path = BANK_A, **form) -> dict:
    data = {"account_id": str(account_id), **{k: v if isinstance(v, str) else json.dumps(v) for k, v in form.items()}}
    response = client.post(path, data=data, files={"file": (path_file.name, path_file.read_bytes())})
    assert response.status_code in (200, 201), response.text
    return response.json()


def _review(client, account_id: int, **form) -> dict:
    return _send(client, "/cashflow/imports/preview", account_id, with_outcome="true", **form)


def _by_label(rows: list[dict]) -> dict[str, dict]:
    return {row["label"]: row for row in rows if row["label"]}


class TestReview:
    def test_shows_the_categories_saving_will_set(self, user):
        categories = _categories(user)
        account = _account(user)
        _rule(user, "BOULANGERIE", category_id=categories["food.groceries"])
        _rule(user, "SALAIRE", category_id=categories["income.salary"])

        review = _review(user, account)
        _send(user, "/cashflow/imports", account)

        saved = {t["label"]: t for t in user.get("/cashflow/transactions").json()}
        rows = _by_label(review["rows"])
        assert {label: (row["category_id"], row["category_by_rule"]) for label, row in rows.items()} == {
            label: (t["category_id"], t["category_source"] == "rule") for label, t in saved.items()
        }
        assert rows["CB BOULANGERIE"]["category_id"] == categories["food.groceries"]
        assert (review["sorted_by_rules"], review["left_to_categorize"]) == (2, 2)

    def test_saves_nothing(self, user):
        categories = _categories(user)
        account = _account(user)
        _rule(user, "BOULANGERIE", category_id=categories["food.groceries"])

        _review(user, account)

        assert user.get("/cashflow/transactions").json() == []
        assert user.get("/cashflow/imports").json() == []
        assert user.get("/cashflow/payees").json() == []
        assert user.get("/cashflow/csv-layouts").json() == []
        # The real import afterwards adds all four rows.
        assert _send(user, "/cashflow/imports", account)["new_count"] == 4

    def test_a_transfer_between_your_own_accounts(self, user):
        checking, savings = _account(user), _account(user, "Livret A", "regulated_savings")
        user.post(
            "/cashflow/transactions",
            json={"account_id": savings, "date": "2026-03-05", "amount": "12.30", "label": "VIR COMPTE"},
        )

        review = _review(user, checking)

        bakery = _by_label(review["rows"])["CB BOULANGERIE"]
        assert (bakery["transfer_account_id"], bakery["category_id"]) == (savings, None)
        assert review["left_to_categorize"] == 3  # the transfer needs no category

    def test_a_repayment_a_rule_recognises(self, user):
        account = _account(user)
        loan = user.post(
            "/liabilities",
            json={"name": "Prêt", "type": "consumer_loan", "initial_amount": "5000", "remaining_amount": "4000"},
        ).json()
        _rule(user, "PRLV", repayment_liability_id=loan["id"])

        rows = _review(user, account)["rows"]
        _send(user, "/cashflow/imports", account)

        [repayment] = [row for row in rows if row["repayment_liability_id"] is not None]
        assert (repayment["repayment_liability_id"], repayment["amount"]) == (loan["id"], "-89.90")
        assert _by_label(rows)["CB BOULANGERIE"]["repayment_liability_id"] is None
        [saved] = [t for t in user.get("/cashflow/transactions").json() if t["repayment_of"] is not None]
        assert (saved["repayment_of"], saved["amount"]) == (loan["id"], "-89.90")

    def test_rows_already_imported_show_their_category(self, user):
        categories = _categories(user)
        account = _account(user)
        _send(user, "/cashflow/imports", account)
        bakery = next(t for t in user.get("/cashflow/transactions").json() if t["label"] == "CB BOULANGERIE")
        user.patch(f"/cashflow/transactions/{bakery['id']}", json={"category_id": categories["food.groceries"]})

        for review in (_review(user, account), _send(user, "/cashflow/imports/preview", account)):
            row = _by_label(review["rows"])["CB BOULANGERIE"]
            assert (row["status"], row["category_id"]) == ("duplicate", categories["food.groceries"])

    def test_the_files_dates(self, user):
        review = _send(user, "/cashflow/imports/preview", _account(user))
        assert (review["date_from"], review["date_to"]) == ("2026-03-01", "2026-03-05")
        # Without with_outcome, nothing is rehearsed.
        assert (review["sorted_by_rules"], review["left_to_categorize"]) == (None, None)


class TestRememberLayout:
    def test_a_layout_is_remembered_by_default(self, user):
        account = _account(user)
        _send(user, "/cashflow/imports", account, path_file=CSV_FILE, csv_layout=CSV_LAYOUT)
        assert [line["account_id"] for line in user.get("/cashflow/csv-layouts").json()] == [account]

    def test_unless_asked_not_to(self, user):
        account = _account(user)
        _send(user, "/cashflow/imports", account, path_file=CSV_FILE, csv_layout=CSV_LAYOUT, remember_layout="false")
        assert user.get("/cashflow/csv-layouts").json() == []
