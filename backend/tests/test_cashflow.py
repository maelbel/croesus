"""The cash flow ledger through its API: importing bank files, duplicates, the derived balance,
reconciliation, undo, manual transactions and isolation between owners."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.rate_limit import limiter
from app.modules.cashflow.models import Import
from app.modules.cashflow.services.ledger import LEDGER_VALUATION_NOTE

FIXTURES = Path(__file__).parent / "fixtures" / "ofx"
BANK_A = "bank_a_ofx1_cp1252.ofx"  # 4 rows, 2026-03-01..05, net +2005.30, closing balance 3105.30
BANK_B = "bank_b_ofx1_no_fitid.ofx"  # 3 rows without FITID, two identical coffees on 2026-03-10


@pytest.fixture
def user(api):
    alice = api.create_user("alice")
    return api.act_as(alice)


def _account(client, type_="checking", currency="EUR") -> int:
    response = client.post("/accounts", json={"name": "Compte", "type": type_, "currency": currency})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _upload(client, account_id: int, name: str = BANK_A, *, data: bytes | None = None, preview: bool = False):
    body = data if data is not None else (FIXTURES / name).read_bytes()
    path = "/cashflow/imports/preview" if preview else "/cashflow/imports"
    return client.post(path, data={"account_id": str(account_id)}, files={"file": (name, body)})


def _transactions(client, **params) -> list[dict]:
    return client.get("/cashflow/transactions", params=params).json()


def _valuations(client, account_id: int) -> dict[str, tuple[str, str | None]]:
    rows = client.get("/valuations", params={"account_id": account_id}).json()
    return {row["date"]: (row["value"], row["note"]) for row in rows}


def _manual_value(client, account_id: int, day: str, value: str) -> None:
    response = client.post("/valuations", json={"account_id": account_id, "date": day, "value": value})
    assert response.status_code == 201, response.text


class TestImport:
    def test_preview_saves_nothing_and_shows_every_row(self, user):
        account = _account(user)

        preview = _upload(user, account, preview=True).json()

        assert (preview["new_count"], preview["duplicate_count"], preview["rejected_count"]) == (4, 0, 0)
        assert [row["status"] for row in preview["rows"]] == ["new"] * 4
        assert preview["rows"][0]["label"] == "CB CAFÉ DU MARCHÉ FACTURE CARTE DU 28/02"
        assert _transactions(user) == []

    def test_importing_the_same_file_twice_adds_nothing_the_second_time(self, user):
        account = _account(user)

        first = _upload(user, account).json()
        second = _upload(user, account).json()

        assert (first["new_count"], first["duplicate_count"]) == (4, 0)
        assert (second["new_count"], second["duplicate_count"]) == (0, 4)
        assert len(_transactions(user)) == 4

    def test_two_identical_purchases_on_the_same_day_are_both_kept(self, user):
        account = _account(user)

        assert _upload(user, account, BANK_B).json()["new_count"] == 3
        assert _upload(user, account, BANK_B).json()["new_count"] == 0

        coffees = [t for t in _transactions(user) if t["label"] == "CB COFFEE SHOP"]
        assert [(t["date"], t["amount"]) for t in coffees] == [("2026-03-10", "-3.20")] * 2

    def test_an_overlapping_file_only_adds_what_is_new(self, user):
        account = _account(user)
        _upload(user, account, BANK_B)
        overlapping = (FIXTURES / BANK_B).read_bytes().replace(
            b"<NAME>VIR INTERNE EPARGNE</NAME>\n</STMTTRN>",
            b"<NAME>VIR INTERNE EPARGNE</NAME>\n</STMTTRN>\n<STMTTRN>\n<TRNTYPE>DEBIT</TRNTYPE>\n"
            b"<DTPOSTED>20260313</DTPOSTED>\n<TRNAMT>-5,00</TRNAMT>\n<NAME>CB KIOSQUE</NAME>\n</STMTTRN>",
        )

        result = _upload(user, account, "later.ofx", data=overlapping).json()

        assert (result["new_count"], result["duplicate_count"]) == (1, 3)

    def test_the_file_is_never_kept_and_the_import_is_recorded(self, user):
        account = _account(user)
        _upload(user, account)

        imports = user.get("/cashflow/imports").json()
        assert [(i["file_name"], i["format"], i["new_count"], i["can_undo"]) for i in imports] == [
            (BANK_A, "ofx1", 4, True)
        ]
        assert imports[0]["balance"] == "3105.30"

    @pytest.mark.parametrize(
        ("account_type", "status", "detail"),
        [("brokerage", 422, "Only checking and savings"), ("pea", 422, "Only checking and savings")],
    )
    def test_only_cash_accounts_take_imports(self, user, account_type, status, detail):
        account = _account(user, type_=account_type)
        response = _upload(user, account)
        assert response.status_code == status
        assert detail in response.json()["detail"]

    def test_currency_must_match_the_account(self, user):
        account = _account(user, currency="USD")
        response = _upload(user, account)
        assert response.status_code == 422
        assert response.json()["detail"] == "The file is in EUR but the account is in USD."

    def test_malformed_file_is_rejected_with_its_reason(self, user):
        account = _account(user)
        response = _upload(user, account, "notes.ofx", data=b"just some text")
        assert response.status_code == 422
        assert response.json()["detail"] == "This doesn't look like an OFX or QFX file."

    def test_oversized_upload_is_refused(self, user):
        account = _account(user)
        response = _upload(user, account, "huge.ofx", data=b"OFXHEADER:100\n" + b" " * (6 * 1024 * 1024))
        assert response.status_code == 413

    def test_imports_are_rate_limited(self, user):
        account = _account(user)
        limiter.reset()
        limiter.enabled = True
        try:
            statuses = [_upload(user, account, preview=True).status_code for _ in range(31)]
        finally:
            limiter.enabled = False
            limiter.reset()
        assert statuses[:30] == [200] * 30
        assert statuses[30] == 429


class TestLedgerBalance:
    def test_no_manual_value_means_no_derived_balance_and_a_no_anchor_reconciliation(self, user):
        account = _account(user)

        preview = _upload(user, account, preview=True).json()
        _upload(user, account)

        assert preview["reconciliation"]["status"] == "no_anchor"
        assert preview["reconciliation"]["file_balance"] == "3105.30"
        assert _valuations(user, account) == {}

    def test_balance_is_derived_daily_from_the_nearest_manual_value(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-02-28", "1100.00")

        _upload(user, account)

        assert _valuations(user, account) == {
            "2026-02-28": ("1100.00", None),
            "2026-03-01": ("1057.50", LEDGER_VALUATION_NOTE),
            "2026-03-02": ("967.60", LEDGER_VALUATION_NOTE),
            "2026-03-03": ("3117.60", LEDGER_VALUATION_NOTE),
            "2026-03-05": ("3105.30", LEDGER_VALUATION_NOTE),
        }

    def test_an_anchor_after_the_transactions_works_backwards(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-03-05", "3105.30")

        _upload(user, account)

        values = _valuations(user, account)
        assert values["2026-03-01"] == ("1057.50", LEDGER_VALUATION_NOTE)
        assert values["2026-03-05"] == ("3105.30", None)  # the manual value is untouched

    def test_manual_values_are_never_overwritten_and_moving_one_recomputes(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-02-28", "1100.00")
        _manual_value(user, account, "2026-03-02", "1000.00")
        _upload(user, account)

        assert _valuations(user, account)["2026-03-02"] == ("1000.00", None)
        assert _valuations(user, account)["2026-03-03"] == ("3150.00", LEDGER_VALUATION_NOTE)

        manual = next(
            v for v in user.get("/valuations", params={"account_id": account}).json() if v["date"] == "2026-03-02"
        )
        user.delete(f"/valuations/{manual['id']}")

        assert _valuations(user, account)["2026-03-03"] == ("3117.60", LEDGER_VALUATION_NOTE)

    def test_editing_and_deleting_transactions_recompute_the_balance(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-02-28", "1100.00")
        _upload(user, account)
        salary = next(t for t in _transactions(user) if t["label"] == "VIR SALAIRE MARS")

        user.patch(f"/cashflow/transactions/{salary['id']}", json={"amount": "2000.00"})
        assert _valuations(user, account)["2026-03-05"] == ("2955.30", LEDGER_VALUATION_NOTE)

        user.delete(f"/cashflow/transactions/{salary['id']}")
        assert _valuations(user, account)["2026-03-05"] == ("955.30", LEDGER_VALUATION_NOTE)
        assert "2026-03-03" not in _valuations(user, account)

    def test_net_worth_follows_the_ledger(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-02-28", "1100.00")
        _upload(user, account)

        net_worth = user.get("/dashboard/net-worth", params={"currency": "EUR"}).json()
        # The net worth endpoint returns floats.
        assert Decimal(str(net_worth["total_assets"])).quantize(Decimal("0.01")) == Decimal("3105.30")


class TestReconciliation:
    def test_matching_file_balance(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-02-28", "1100.00")

        preview = _upload(user, account, preview=True).json()
        _upload(user, account)

        assert preview["reconciliation"]["status"] == "matched"
        reconciliation = user.get(f"/cashflow/accounts/{account}/reconciliation").json()
        assert reconciliation["status"] == "matched"
        assert reconciliation["difference"] == "0.00"

    def test_mismatch_is_reported_never_fixed(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-02-28", "1000.00")  # 100 € short of what the bank says

        preview = _upload(user, account, preview=True).json()
        _upload(user, account)

        assert preview["reconciliation"]["status"] == "mismatch"
        reconciliation = user.get(f"/cashflow/accounts/{account}/reconciliation").json()
        assert (reconciliation["status"], reconciliation["difference"]) == ("mismatch", "100.00")
        assert reconciliation["ledger_balance"] == "3005.30"
        assert _valuations(user, account)["2026-03-05"] == ("3005.30", LEDGER_VALUATION_NOTE)

    def test_saving_the_file_balance_as_a_manual_value_starts_the_ledger(self, user):
        account = _account(user)
        _upload(user, account)
        assert user.get(f"/cashflow/accounts/{account}/reconciliation").json()["status"] == "no_anchor"

        _manual_value(user, account, "2026-03-05", "3105.30")

        assert user.get(f"/cashflow/accounts/{account}/reconciliation").json()["status"] == "matched"
        assert _valuations(user, account)["2026-03-01"] == ("1057.50", LEDGER_VALUATION_NOTE)

    def test_file_without_balance(self, user):
        account = _account(user)
        _upload(user, account, BANK_B)
        assert user.get(f"/cashflow/accounts/{account}/reconciliation").json()["status"] == "no_file_balance"

    def test_file_without_balance_says_the_account_has_no_starting_balance(self, user):
        account = _account(user)
        assert _upload(user, account, BANK_B, preview=True).json()["reconciliation"]["has_anchor"] is False
        _upload(user, account, BANK_B)

        reconciliation = user.get(f"/cashflow/accounts/{account}/reconciliation").json()

        assert (reconciliation["status"], reconciliation["has_anchor"]) == ("no_file_balance", False)
        # Nothing is derived without a manual value: the account has no balance at all.
        assert _valuations(user, account) == {}

    def test_a_manual_value_gives_the_account_a_starting_balance(self, user):
        account = _account(user)
        _upload(user, account, BANK_B)

        _manual_value(user, account, "2026-02-28", "1100.00")

        assert user.get(f"/cashflow/accounts/{account}/reconciliation").json()["has_anchor"] is True
        assert _upload(user, account, BANK_B, preview=True).json()["reconciliation"]["has_anchor"] is True

    def test_has_anchor_follows_the_status_when_the_file_has_a_balance(self, user):
        account = _account(user)
        _upload(user, account)
        assert user.get(f"/cashflow/accounts/{account}/reconciliation").json()["has_anchor"] is False

        _manual_value(user, account, "2026-03-05", "3105.30")

        assert user.get(f"/cashflow/accounts/{account}/reconciliation").json()["has_anchor"] is True


class TestUndo:
    def test_undo_removes_the_imports_transactions_even_edited_ones(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-02-28", "1100.00")
        _upload(user, account)
        manual = user.post(
            "/cashflow/transactions",
            json={"account_id": account, "date": "2026-03-04", "amount": "-1.00", "label": "Cash"},
        ).json()
        imported = _transactions(user)[-1]
        user.patch(f"/cashflow/transactions/{imported['id']}", json={"note": "edited"})
        bank_import = user.get("/cashflow/imports").json()[0]

        assert user.delete(f"/cashflow/imports/{bank_import['id']}").status_code == 204

        assert [t["id"] for t in _transactions(user)] == [manual["id"]]
        [undone] = user.get("/cashflow/imports").json()
        assert (undone["id"], undone["removed_count"], undone["can_undo"]) == (bank_import["id"], 4, False)
        assert undone["undone_at"] is not None
        assert _valuations(user, account)["2026-03-04"] == ("1099.00", LEDGER_VALUATION_NOTE)
        assert "2026-03-05" not in _valuations(user, account)

    def test_undo_is_refused_after_30_days(self, api, user):
        account = _account(user)
        _upload(user, account)
        bank_import = user.get("/cashflow/imports").json()[0]
        with api.session_factory() as db:
            db.get(Import, bank_import["id"]).imported_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=31)
            db.commit()

        assert user.get("/cashflow/imports").json()[0]["can_undo"] is False
        response = user.delete(f"/cashflow/imports/{bank_import['id']}")
        assert response.status_code == 409
        assert len(_transactions(user)) == 4

    def test_an_undone_import_cannot_be_undone_again(self, user):
        account = _account(user)
        _upload(user, account)
        import_id = user.get("/cashflow/imports").json()[0]["id"]
        user.delete(f"/cashflow/imports/{import_id}")

        response = user.delete(f"/cashflow/imports/{import_id}")

        assert response.status_code == 409
        assert "already been undone" in response.json()["detail"]

    def test_an_undone_file_no_longer_checks_the_account(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-02-28", "1100.00")
        _upload(user, account)
        assert user.get(f"/cashflow/accounts/{account}/reconciliation").json()["status"] == "matched"

        user.delete(f"/cashflow/imports/{user.get('/cashflow/imports').json()[0]['id']}")

        assert user.get(f"/cashflow/accounts/{account}/reconciliation").json()["status"] == "no_file_balance"

    def test_reimporting_after_undo_adds_the_rows_again(self, user):
        account = _account(user)
        _upload(user, account)
        user.delete(f"/cashflow/imports/{user.get('/cashflow/imports').json()[0]['id']}")

        assert _upload(user, account).json()["new_count"] == 4


class TestImportCheck:
    """The balance check made when an import is confirmed is kept for the history."""

    def _check(self, client) -> tuple[str | None, str | None]:
        latest = client.get("/cashflow/imports").json()[0]
        return latest["check_status"], latest["check_difference"]

    def test_a_matching_balance(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-02-28", "1100.00")  # + 2005.30 = the file's 3105.30
        _upload(user, account)
        assert self._check(user) == ("matched", "0.00")

    def test_a_balance_off_keeps_the_difference(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-02-28", "1000.00")
        _upload(user, account)
        assert self._check(user) == ("mismatch", "100.00")

    def test_without_a_starting_balance(self, user):
        _upload(user, _account(user))
        assert self._check(user) == ("no_anchor", None)

    def test_it_stays_as_it_was_when_the_ledger_changes_later(self, user):
        account = _account(user)
        _manual_value(user, account, "2026-02-28", "1100.00")
        _upload(user, account)
        user.post("/cashflow/transactions", json={"account_id": account, "date": "2026-03-02", "amount": "-5", "label": "x"})

        assert self._check(user) == ("matched", "0.00")
        assert user.get(f"/cashflow/accounts/{account}/reconciliation").json()["status"] == "mismatch"


class TestTransactions:
    def test_manual_crud_and_clean_label(self, user):
        account = _account(user)
        created = user.post(
            "/cashflow/transactions",
            json={"account_id": account, "date": "2026-04-01", "amount": "-8.40", "label": "  CB   MARCHÉ  "},
        )
        assert created.status_code == 201
        assert created.json()["label_clean"] == "CB MARCHÉ"

        updated = user.patch(f"/cashflow/transactions/{created.json()['id']}", json={"label": "Market"}).json()
        assert (updated["label"], updated["label_clean"]) == ("Market", "Market")
        assert user.delete(f"/cashflow/transactions/{updated['id']}").status_code == 204

    def test_filters_search_and_order(self, user):
        account = _account(user)
        other = _account(user)
        _upload(user, account)
        _upload(user, other, BANK_B)

        assert [t["date"] for t in _transactions(user, account_id=account)] == [
            "2026-03-05",
            "2026-03-03",
            "2026-03-02",
            "2026-03-01",
        ]
        assert len(_transactions(user, date_from="2026-03-02", date_to="2026-03-10")) == 5
        assert len(_transactions(user, search="ÉLECTRICITÉ")) == 1
        assert [t["label"] for t in _transactions(user, search="salaire")] == ["VIR SALAIRE MARS"]
        assert _transactions(user, search="100%") == []  # wildcards are literal

    def test_only_cash_accounts_take_manual_transactions(self, user):
        account = _account(user, type_="brokerage")
        response = user.post(
            "/cashflow/transactions", json={"account_id": account, "date": "2026-04-01", "amount": "1", "label": "x"}
        )
        assert response.status_code == 422

    def test_deleting_an_account_removes_its_ledger(self, user):
        account = _account(user)
        _upload(user, account)

        assert user.delete(f"/accounts/{account}").status_code == 204

        assert _transactions(user) == []
        assert user.get("/cashflow/imports").json() == []


class TestOwnership:
    def test_another_owner_sees_and_touches_nothing(self, api):
        alice, bob = api.create_user("alice"), api.create_user("bob")
        client = api.act_as(alice)
        account = _account(client)
        _upload(client, account)
        transaction_id = _transactions(client)[0]["id"]
        import_id = client.get("/cashflow/imports").json()[0]["id"]

        client = api.act_as(bob)
        assert _transactions(client) == []
        assert client.get("/cashflow/imports").json() == []
        assert client.patch(f"/cashflow/transactions/{transaction_id}", json={"note": "x"}).status_code == 404
        assert client.delete(f"/cashflow/transactions/{transaction_id}").status_code == 404
        assert client.delete(f"/cashflow/imports/{import_id}").status_code == 404
        assert client.get(f"/cashflow/accounts/{account}/reconciliation").status_code == 404
        assert _upload(client, account).status_code == 404
        response = client.post(
            "/cashflow/transactions", json={"account_id": account, "date": "2026-04-01", "amount": "1", "label": "x"}
        )
        assert response.status_code == 404

        assert len(_transactions(api.act_as(alice))) == 4
