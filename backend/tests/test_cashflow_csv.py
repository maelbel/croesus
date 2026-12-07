"""CSV import through the API: inspecting a file, previewing with a layout, importing, and the
layout remembered per account."""

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
FR_FILE = "bank_e_fr_debit_credit.csv"
FR_LAYOUT = {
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


def _account(client) -> int:
    return client.post("/accounts", json={"name": "Compte", "type": "checking"}).json()["id"]


def _post(client, path: str, account_id: int, name: str = FR_FILE, layout: dict | None = None, data: bytes | None = None):
    body = data if data is not None else (FIXTURES / "csv" / name).read_bytes()
    form = {"account_id": str(account_id)}
    if layout is not None:
        form["csv_layout"] = json.dumps(layout)
    return client.post(path, data=form, files={"file": (name, body)})


class TestInspect:
    def test_csv_file_shows_rows_and_detected_layout(self, user):
        account = _account(user)

        result = _post(user, "/cashflow/imports/inspect", account).json()

        assert result["format"] == "csv"
        assert result["rows"][3] == ["Date", "Libellé", "Débit", "Crédit", "Solde"]
        assert result["column_count"] == 5
        assert result["detected"] == {**FR_LAYOUT, "amount_column": None}
        assert result["saved_layout"] is None

    def test_ofx_file_needs_no_mapping(self, user):
        account = _account(user)
        ofx = (FIXTURES / "ofx" / "bank_c_ofx2.ofx").read_bytes()

        result = _post(user, "/cashflow/imports/inspect", account, name="statement.ofx", data=ofx).json()

        assert result == {
            "format": "ofx",
            "rows": [],
            "column_count": 0,
            "detected": None,
            "saved_layout": None,
            "saved_layout_fits": False,
        }

    def test_rows_can_be_split_with_another_separator(self, user):
        account = _account(user)
        response = user.post(
            "/cashflow/imports/inspect",
            data={"account_id": str(account), "delimiter": ","},
            files={"file": (FR_FILE, (FIXTURES / "csv" / FR_FILE).read_bytes())},
        )
        assert response.json()["rows"][3] == ["Date;Libellé;Débit;Crédit;Solde"]


class TestPreviewAndImport:
    def test_a_csv_file_needs_a_layout(self, user):
        account = _account(user)
        response = _post(user, "/cashflow/imports/preview", account)
        assert response.status_code == 422
        assert response.json()["detail"] == "This is a CSV file: choose how to read its columns first."

    def test_preview_reads_every_row_with_the_layout(self, user):
        account = _account(user)

        preview = _post(user, "/cashflow/imports/preview", account, layout=FR_LAYOUT).json()

        assert (preview["format"], preview["new_count"], preview["rejected_count"]) == ("csv", 4, 0)
        assert [(r["date"], r["amount"], r["label"]) for r in preview["rows"]][:2] == [
            ("2026-03-05", "-12.30", "CB BOULANGERIE"),
            ("2026-03-03", "2150.00", "VIR SALAIRE MARS"),
        ]
        assert preview["reconciliation"]["file_balance"] == "3105.30"

    def test_wrong_settings_give_a_clear_error(self, user):
        account = _account(user)

        response = _post(user, "/cashflow/imports/preview", account, layout={**FR_LAYOUT, "date_format": "yyyy-mm-dd"})

        assert response.status_code == 422
        assert response.json()["detail"].startswith("No row could be read with these settings. Line 5:")
        assert "isn't a date in yyyy-mm-dd" in response.json()["detail"]

    def test_invalid_layout_json_is_refused(self, user):
        account = _account(user)
        response = _post(user, "/cashflow/imports/preview", account, layout={**FR_LAYOUT, "amount_column": 2})
        assert response.status_code == 422
        assert response.json()["detail"].startswith("Invalid CSV settings:")

    def test_import_twice_adds_nothing_and_identical_same_day_rows_are_kept(self, user):
        account = _account(user)
        layout = {**FR_LAYOUT, "skip_rows": 0, "debit_column": None, "credit_column": None, "balance_column": None, "amount_column": 2}

        first = _post(user, "/cashflow/imports", account, name="bank_f_fr_signed.csv", layout=layout).json()
        second = _post(user, "/cashflow/imports", account, name="bank_f_fr_signed.csv", layout=layout).json()

        assert (first["format"], first["new_count"], second["new_count"], second["duplicate_count"]) == ("csv", 4, 0, 4)
        coffees = [t for t in user.get("/cashflow/transactions").json() if t["label"] == "CB COFFEE SHOP; PARIS"]
        assert len(coffees) == 2


class TestSavedLayout:
    def test_import_saves_the_layout_and_the_next_file_reuses_it(self, user):
        account = _account(user)
        _post(user, "/cashflow/imports", account, layout=FR_LAYOUT)

        result = _post(user, "/cashflow/imports/inspect", account).json()

        assert result["saved_layout"] == {**FR_LAYOUT, "amount_column": None}
        assert result["saved_layout_fits"] is True

    def test_an_edited_layout_replaces_the_saved_one(self, user):
        account = _account(user)
        _post(user, "/cashflow/imports", account, layout=FR_LAYOUT)
        edited = {**FR_LAYOUT, "balance_column": None}

        _post(user, "/cashflow/imports", account, layout=edited)

        assert _post(user, "/cashflow/imports/inspect", account).json()["saved_layout"]["balance_column"] is None

    def test_a_saved_layout_that_no_longer_fits_is_flagged(self, user):
        account = _account(user)
        _post(user, "/cashflow/imports", account, layout=FR_LAYOUT)  # needs 5 columns

        result = _post(user, "/cashflow/imports/inspect", account, name="bank_g_en_comma.csv").json()

        assert result["saved_layout_fits"] is False

    def test_layouts_are_per_account_and_go_with_it(self, user):
        first, second = _account(user), _account(user)
        _post(user, "/cashflow/imports", first, layout=FR_LAYOUT)

        assert _post(user, "/cashflow/imports/inspect", second).json()["saved_layout"] is None

        user.delete(f"/accounts/{first}")
        replacement = _account(user)
        assert _post(user, "/cashflow/imports/inspect", replacement).json()["saved_layout"] is None

    def test_another_owner_never_sees_the_layout(self, api):
        alice, bob = api.create_user("alice"), api.create_user("bob")
        account = _account(api.act_as(alice))
        _post(api.act_as(alice), "/cashflow/imports", account, layout=FR_LAYOUT)

        assert _post(api.act_as(bob), "/cashflow/imports/inspect", account).status_code == 404


class TestEditLayouts:
    """Saved CSV layouts, listed and edited on the Imports tab."""

    def test_lists_the_layout_saved_for_each_account(self, user):
        first, second = _account(user), _account(user)
        _post(user, "/cashflow/imports", first, layout=FR_LAYOUT)

        [saved] = user.get("/cashflow/csv-layouts").json()

        assert saved["account_id"] == first
        assert saved["layout"] == {**FR_LAYOUT, "amount_column": None}
        assert saved["updated_at"]
        assert second not in [line["account_id"] for line in user.get("/cashflow/csv-layouts").json()]

    def test_an_edited_layout_is_used_for_the_next_file(self, user):
        account = _account(user)
        _post(user, "/cashflow/imports", account, layout=FR_LAYOUT)
        edited = {**FR_LAYOUT, "balance_column": None, "label_columns": [1, 4]}

        response = user.put(f"/cashflow/csv-layouts/{account}", json=edited)

        assert response.status_code == 200, response.text
        assert response.json()["layout"]["label_columns"] == [1, 4]
        assert _post(user, "/cashflow/imports/inspect", account).json()["saved_layout"]["label_columns"] == [1, 4]

    def test_a_layout_can_be_saved_before_any_import(self, user):
        account = _account(user)
        assert user.put(f"/cashflow/csv-layouts/{account}", json=FR_LAYOUT).status_code == 200
        assert _post(user, "/cashflow/imports/inspect", account).json()["saved_layout_fits"] is True

    def test_an_invalid_layout_is_refused(self, user):
        account = _account(user)
        no_amount = {**FR_LAYOUT, "debit_column": None, "credit_column": None}
        assert user.put(f"/cashflow/csv-layouts/{account}", json=no_amount).status_code == 422
        assert user.get("/cashflow/csv-layouts").json() == []

    def test_only_your_own_cash_accounts(self, api):
        alice, bob = api.create_user("alice"), api.create_user("bob")
        account = _account(api.act_as(alice))
        brokerage = api.act_as(bob).post("/accounts", json={"name": "PEA", "type": "pea"}).json()["id"]

        assert api.act_as(bob).put(f"/cashflow/csv-layouts/{account}", json=FR_LAYOUT).status_code == 404
        assert api.act_as(bob).put(f"/cashflow/csv-layouts/{brokerage}", json=FR_LAYOUT).status_code == 422
        assert api.act_as(bob).get("/cashflow/csv-layouts").json() == []
