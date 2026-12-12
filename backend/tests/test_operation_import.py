"""Importing investment operations (#188, PR a): reading OFX and CSV histories, type labels, dedup,
the review, saving, undo and the account's operations list."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.rate_limit import limiter
from app.modules.wealth.models import OperationCsvLayout as OperationCsvLayoutRow
from app.modules.wealth.models import OperationImport, OperationType
from app.modules.wealth.schemas.operation_import import OperationCsvLayout
from app.modules.wealth.services.operation_import.csv import (
    detect_operation_layout,
    guess_type,
    read_operations_csv,
)
from app.modules.wealth.services.operation_import.ofx import parse_operations_ofx
from app.platform.file_import.csv import CsvError, decode_csv
from app.platform.file_import.ofx import OfxError

FIXTURES = Path(__file__).parent / "fixtures" / "operations"
OFX2 = "broker_history_ofx2.ofx"  # 10 records read into 11 operations (a reinvestment is two), 1 transfer rejected
CSV_FR = "broker_history_fr.csv"  # cp1252, ";", "1 234,56", French labels; two identical custody fees; 1 unknown label

TOTAL, WORLD = "FR0000120271", "IE00B4L5Y983"
B, S, DIV, INT, FEE, TAX, DEP, WD, SPLIT = (
    OperationType.BUY, OperationType.SELL, OperationType.DIVIDEND, OperationType.INTEREST, OperationType.FEE,
    OperationType.TAX, OperationType.DEPOSIT, OperationType.WITHDRAWAL, OperationType.SPLIT,
)

FR_LAYOUT = OperationCsvLayout(
    delimiter=";", decimal_mark=",", date_format="dd/mm/yyyy", skip_rows=1, has_header=True,
    date_column=0, type_column=1, name_column=2, isin_column=3, quantity_column=4, price_column=5,
    fees_column=6, amount_column=7,
)


def _bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


# --- Reading files -----------------------------------------------------------------------------


class TestOfx:
    def test_every_supported_record(self):
        statement = parse_operations_ofx(_bytes(OFX2))
        assert (statement.format, statement.currency) == ("ofx2", "EUR")
        assert [o.type for o in statement.operations] == [DEP, B, B, DIV, DIV, B, S, FEE, FEE, SPLIT, WD]
        assert [r.reason for r in statement.rejected] == ["securities transfers aren't supported"]

    def test_a_buy_with_its_fees_and_security(self):
        buy = parse_operations_ofx(_bytes(OFX2)).operations[1]
        assert (buy.date, buy.isin, buy.symbol, buy.name) == (date(2026, 1, 10), TOTAL, "TTE.PA", "TotalEnergies SE")
        assert (buy.quantity, buy.price, buy.fees, buy.amount) == (Decimal(30), Decimal(55), Decimal("6.95"), Decimal("-1656.95"))
        assert (buy.label, buy.fitid) == ("ACHAT TOTALENERGIES", "B1")

    def test_signs_come_from_the_type(self):
        operations = parse_operations_ofx(_bytes(OFX2)).operations
        sale = operations[6]
        assert (sale.quantity, sale.amount) == (Decimal(10), Decimal("598.00"))  # UNITS -10 in the file
        assert [o.amount for o in operations if o.type in (DEP, WD)] == [Decimal("5000.00"), Decimal("-200.00")]
        assert [o.amount for o in operations if o.type == FEE] == [Decimal("-12.00"), Decimal("-3.10")]

    def test_a_reinvestment_is_a_dividend_and_a_buy(self):
        dividend, buy = parse_operations_ofx(_bytes(OFX2)).operations[4:6]
        assert (dividend.type, dividend.amount, dividend.fitid) == (DIV, Decimal("98.40"), "R1:income")
        assert (buy.type, buy.amount, buy.quantity, buy.fitid) == (B, Decimal("-98.40"), Decimal(1), "R1:buy")

    def test_a_split_and_its_ratio(self):
        split = parse_operations_ofx(_bytes(OFX2)).operations[9]
        assert (split.isin, split.split_ratio, split.amount) == (TOTAL, Decimal(2), Decimal(0))

    def test_ofx1(self):
        data = (
            b"OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nCHARSET:1252\n\n<OFX><INVSTMTMSGSRSV1><INVSTMTTRNRS><INVSTMTRS>"
            b"<CURDEF>EUR<INVTRANLIST><DTSTART>20260101<DTEND>20260131<INCOME><INVTRAN><FITID>X1<DTTRADE>20260115"
            b"</INVTRAN><SECID><UNIQUEID>FR0000120271<UNIQUEIDTYPE>ISIN</SECID><INCOMETYPE>INTEREST<TOTAL>1,50"
            b"</INCOME></INVTRANLIST></INVSTMTRS></INVSTMTTRNRS></INVSTMTMSGSRSV1></OFX>"
        )
        statement = parse_operations_ofx(data)
        (interest,) = statement.operations
        assert (statement.format, interest.type, interest.amount, interest.name) == ("ofx1", INT, Decimal("1.50"), TOTAL)

    def test_a_bank_statement_is_refused_with_a_hint(self):
        bank = (Path(__file__).parent / "fixtures" / "ofx" / "bank_c_ofx2.ofx").read_bytes()
        with pytest.raises(OfxError, match="bank statement, not investment operations"):
            parse_operations_ofx(bank)


class TestTypeLabels:
    @pytest.mark.parametrize(
        ("label", "expected"),
        [
            ("Achat comptant", B), ("ACHAT SRD", B), ("Vente", S), ("Cession", S), ("Coupon", DIV),
            ("Dividende", DIV), ("Intérêts", INT), ("Frais de courtage", FEE), ("Droits de garde", FEE),
            ("Frais sur achat", FEE), ("Prélèvements sociaux", TAX), ("TTF", TAX), ("Versement", DEP),
            ("Dépôt d'espèces", DEP), ("Retrait", WD), ("Buy", B), ("Sell", S), ("Withdrawal", WD),
        ],
    )
    def test_common_labels_are_guessed(self, label, expected):
        assert guess_type(label) == expected

    @pytest.mark.parametrize("label", ["Opération sur titres", "Divers", ""])
    def test_other_labels_need_choosing(self, label):
        assert guess_type(label) is None


class TestCsv:
    def test_french_broker_history(self):
        statement = read_operations_csv(_bytes(CSV_FR), FR_LAYOUT)
        assert [o.type for o in statement.operations] == [DEP, B, DIV, TAX, S, FEE, FEE]
        deposit, buy, _, tax, *_ = statement.operations
        assert deposit.amount == Decimal("5000.00")
        assert (buy.isin, buy.quantity, buy.price, buy.fees, buy.amount) == (TOTAL, Decimal(30), Decimal(55), Decimal("6.95"), Decimal("-1656.95"))
        assert tax.amount == Decimal("-4.08")
        assert [(r.index, r.reason) for r in statement.rejected] == [(10, "type 'Opération sur titres' isn't mapped")]
        assert statement.label_counts["Droits de garde"] == 2

    def test_the_layout_mapping_wins_over_the_guess_and_can_ignore(self):
        layout = FR_LAYOUT.model_copy(update={"type_labels": {"Droits de garde": "ignore", "Opération sur titres": "ignore", "Coupon": "interest"}})
        statement = read_operations_csv(_bytes(CSV_FR), layout)
        assert [o.type for o in statement.operations] == [DEP, B, INT, TAX, S]
        assert (statement.ignored_count, statement.rejected) == (3, [])

    def test_the_sign_comes_from_the_type_not_the_file(self):
        data = b"Date;Type;Montant\n05/01/2026;Retrait;200,00\n06/01/2026;Versement;-300,00\n"
        layout = OperationCsvLayout(delimiter=";", decimal_mark=",", date_format="dd/mm/yyyy", date_column=0, type_column=1, amount_column=2)
        assert [o.amount for o in read_operations_csv(data, layout).operations] == [Decimal("-200.00"), Decimal("300.00")]

    def test_a_trade_needs_a_security_and_a_quantity(self):
        data = "Date;Type;Montant;Qté\n05/01/2026;Achat;-100,00;\n".encode()
        layout = OperationCsvLayout(delimiter=";", decimal_mark=",", date_format="dd/mm/yyyy", date_column=0, type_column=1,
                                    amount_column=2, quantity_column=3)
        with pytest.raises(CsvError, match="a buy needs a security"):
            read_operations_csv(data, layout)

    def test_splits_come_from_ofx_only(self):
        layout = FR_LAYOUT.model_copy(update={"type_labels": {"Opération sur titres": "split"}})
        rejected = read_operations_csv(_bytes(CSV_FR), layout).rejected
        assert rejected[0].reason == "splits can't be read from a CSV file (import them from OFX)"

    def test_layout_is_guessed_from_the_header(self):
        draft = detect_operation_layout(decode_csv(_bytes(CSV_FR)))
        assert (draft.delimiter, draft.decimal_mark, draft.date_format, draft.skip_rows) == (";", ",", "dd/mm/yyyy", 1)
        assert (draft.date_column, draft.type_column, draft.name_column, draft.isin_column) == (0, 1, 2, 3)
        assert (draft.quantity_column, draft.price_column, draft.fees_column, draft.amount_column) == (4, 5, 6, 7)

    def test_a_column_can_only_have_one_role(self):
        with pytest.raises(ValueError, match="one role"):
            OperationCsvLayout(delimiter=";", decimal_mark=",", date_format="dd/mm/yyyy", date_column=0, type_column=0, amount_column=1)


# --- Through the API ---------------------------------------------------------------------------


@pytest.fixture
def alice(api):
    user = api.create_user("alice")
    return api, user, api.act_as(user)


@pytest.fixture
def client(alice):
    return alice[2]


def _account(client, type_="pea", currency="EUR") -> int:
    response = client.post("/accounts", json={"name": "PEA", "type": type_, "currency": currency})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _send(client, account: int, name: str, *, step: str = "", layout=None, data: bytes | None = None):
    form = {"csv_layout": layout.model_dump_json()} if layout is not None else {}
    path = f"/accounts/{account}/operation-imports" + (f"/{step}" if step else "")
    return client.post(path, data=form, files={"file": (name, data if data is not None else _bytes(name))})


def _preview(client, account: int, name: str, **kwargs) -> dict:
    response = _send(client, account, name, step="preview", **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def _confirm(client, account: int, name: str, **kwargs) -> dict:
    response = _send(client, account, name, **kwargs)
    assert response.status_code == 201, response.text
    return response.json()


def _operations(client, account: int, **params) -> dict:
    response = client.get(f"/accounts/{account}/operations", params=params)
    assert response.status_code == 200, response.text
    return response.json()


class TestImport:
    def test_preview_saves_nothing(self, client):
        account = _account(client)
        preview = _preview(client, account, OFX2)
        assert (preview["new_count"], preview["duplicate_count"], preview["rejected_count"]) == (11, 0, 1)
        assert (preview["date_from"], preview["date_to"]) == ("2026-01-05", "2026-06-10")
        assert preview["rows"][-1] == preview["rows"][-1] | {"status": "rejected", "reason": "Operation 11: securities transfers aren't supported"}
        assert _operations(client, account)["total"] == 0

    def test_ofx_imports_and_twice_adds_nothing(self, client):
        account = _account(client)
        assert _confirm(client, account, OFX2)["new_count"] == 11
        again = _preview(client, account, OFX2)
        assert (again["new_count"], again["duplicate_count"]) == (0, 11)
        assert _confirm(client, account, OFX2)["new_count"] == 0
        assert _operations(client, account)["total"] == 11

    def test_french_csv_imports_and_twice_adds_nothing(self, client):
        account = _account(client)
        assert _confirm(client, account, CSV_FR, layout=FR_LAYOUT)["new_count"] == 7  # both custody fees kept
        again = _preview(client, account, CSV_FR, layout=FR_LAYOUT)
        assert (again["new_count"], again["duplicate_count"], again["rejected_count"]) == (0, 7, 1)

    def test_a_split_shows_its_ratio_in_the_review(self, client):
        rows = _preview(client, _account(client), OFX2)["rows"]
        assert [row["split_ratio"] for row in rows if row["type"] == "split"] == ["2.00000000"]

    def test_csv_preview_lists_each_type_label(self, client):
        layout = FR_LAYOUT.model_copy(update={"type_labels": {"Coupon": "dividend"}})
        labels = {label["label"]: label for label in _preview(client, _account(client), CSV_FR, layout=layout)["type_labels"]}
        assert labels["Coupon"] == {"label": "Coupon", "count": 1, "type": "dividend", "guessed": False}
        assert (labels["Droits de garde"]["count"], labels["Droits de garde"]["type"], labels["Droits de garde"]["guessed"]) == (2, "fee", True)
        assert (labels["Opération sur titres"]["type"], labels["Opération sur titres"]["guessed"]) == (None, False)
        assert next(iter(labels)) == "Droits de garde"  # most frequent first

    def test_operations_are_matched_to_holdings(self, client):
        account = _account(client)
        held = client.post("/assets", json={"account_id": account, "name": "Total", "isin": TOTAL, "asset_class": "stock",
                                            "quantity": "20", "unit_cost": "50"}).json()["id"]
        _confirm(client, account, OFX2)
        items = _operations(client, account, limit=50)["items"]
        assert {o["asset_id"] for o in items if o["isin"] == TOTAL} == {held}
        assert {o["asset_id"] for o in items if o["isin"] == WORLD} == {None}  # not held: kept unmatched

        client.delete(f"/assets/{held}")
        assert {o["asset_id"] for o in _operations(client, account)["items"]} == {None}

    def test_csv_needs_a_layout(self, client):
        response = _send(client, _account(client), CSV_FR, step="preview")
        assert (response.status_code, response.json()["detail"]) == (422, "This is a CSV file: choose how to read its columns first.")

    def test_only_broker_accounts(self, client):
        response = _send(client, _account(client, "checking"), OFX2, step="preview")
        assert response.status_code == 422
        assert "PEA, brokerage, PER or crypto" in response.json()["detail"]

    def test_currency_must_match(self, client):
        response = _send(client, _account(client, currency="USD"), OFX2, step="preview")
        assert response.json()["detail"] == "The file is in EUR but the account is in USD."


class TestUndo:
    def test_removes_exactly_the_imports_operations(self, client):
        account = _account(client)
        first = _confirm(client, account, CSV_FR, layout=FR_LAYOUT)
        _confirm(client, account, OFX2)  # different keys: none of these are duplicates of the CSV's
        assert _operations(client, account)["total"] == 18

        assert client.delete(f"/accounts/{account}/operation-imports/{first['id']}").status_code == 204
        assert _operations(client, account)["total"] == 11
        history = client.get(f"/accounts/{account}/operation-imports").json()
        undone = next(h for h in history if h["id"] == first["id"])
        assert (undone["removed_count"], undone["can_undo"], undone["undone_at"] is not None) == (7, False, True)
        assert _confirm(client, account, CSV_FR, layout=FR_LAYOUT)["new_count"] == 7  # can be imported again

    def test_not_twice_and_not_after_30_days(self, alice):
        api, _, client = alice
        account = _account(client)
        record = _confirm(client, account, OFX2)
        client.delete(f"/accounts/{account}/operation-imports/{record['id']}")
        assert client.delete(f"/accounts/{account}/operation-imports/{record['id']}").status_code == 409

        old = _confirm(client, account, OFX2)
        with api.session_factory() as db:
            db.get(OperationImport, old["id"]).imported_at = datetime(2026, 1, 1, tzinfo=UTC).replace(tzinfo=None)
            db.commit()
        response = client.delete(f"/accounts/{account}/operation-imports/{old['id']}")
        assert (response.status_code, response.json()["detail"]) == (409, "Imports can only be undone within 30 days.")


class TestList:
    def test_newest_first_filtered_and_paged(self, client):
        account = _account(client)
        _confirm(client, account, OFX2)
        page = _operations(client, account, limit=3)
        assert (page["total"], [o["date"] for o in page["items"]]) == (11, ["2026-06-10", "2026-06-01", "2026-05-31"])
        assert [o["date"] for o in _operations(client, account, limit=3, offset=3)["items"]] == ["2026-05-30", "2026-05-15", "2026-04-02"]
        income = _operations(client, account, type=["dividend", "interest"])
        assert (income["total"], {o["type"] for o in income["items"]}) == (2, {"dividend"})

    def test_an_operation_as_listed(self, client):
        account = _account(client)
        _confirm(client, account, OFX2)
        (split,) = _operations(client, account, type=["split"])["items"]
        assert (split["isin"], split["split_ratio"], split["amount"], split["label"]) == (TOTAL, "2.00000000", "0.00", None)


class TestLayout:
    def test_the_layout_and_its_type_labels_are_remembered(self, client):
        account = _account(client)
        layout = FR_LAYOUT.model_copy(update={"type_labels": {"Opération sur titres": "ignore"}})
        _confirm(client, account, CSV_FR, layout=layout)
        inspection = _send(client, account, CSV_FR, step="inspect").json()
        assert inspection["saved_layout"] == json.loads(layout.model_dump_json())
        assert inspection["saved_layout_fits"] is True

    def test_inspect_guesses_a_csv_and_knows_ofx(self, client):
        account = _account(client)
        inspection = _send(client, account, CSV_FR, step="inspect").json()
        assert (inspection["format"], inspection["detected"]["type_column"], inspection["detected"]["amount_column"]) == ("csv", 1, 7)
        assert _send(client, account, OFX2, step="inspect").json()["format"] == "ofx"


class TestAcrossAccounts:
    """The Import page lists every account's imports and layouts in one call."""

    def test_imports_of_every_account_newest_first(self, client):
        pea, brokerage = _account(client), _account(client, type_="brokerage")
        first = _confirm(client, pea, OFX2)
        second = _confirm(client, brokerage, CSV_FR, layout=FR_LAYOUT)
        client.delete(f"/accounts/{pea}/operation-imports/{first['id']}")

        listed = client.get("/operation-imports").json()

        assert [(r["id"], r["account_id"]) for r in listed] == [(second["id"], brokerage), (first["id"], pea)]
        assert listed[1]["undone_at"] is not None

    def test_layouts_of_every_account(self, client):
        pea, brokerage = _account(client), _account(client, type_="brokerage")
        _confirm(client, brokerage, CSV_FR, layout=FR_LAYOUT)
        _confirm(client, pea, OFX2)

        [saved] = client.get("/operation-csv-layouts").json()

        assert (saved["account_id"], saved["layout"]) == (brokerage, json.loads(FR_LAYOUT.model_dump_json()))
        assert saved["updated_at"]

    def test_a_layout_from_an_older_version_is_left_out(self, alice):
        api, _, client = alice
        _confirm(client, _account(client), CSV_FR, layout=FR_LAYOUT)
        with api.session_factory() as db:
            db.query(OperationCsvLayoutRow).update({"settings": {"delimiter": ";"}})
            db.commit()
        assert client.get("/operation-csv-layouts").json() == []

    def test_only_your_own(self, alice):
        api, _, client = alice
        _confirm(client, _account(client), CSV_FR, layout=FR_LAYOUT)
        bob = api.act_as(api.create_user("bob"))
        assert bob.get("/operation-imports").json() == []
        assert bob.get("/operation-csv-layouts").json() == []


class TestLimits:
    def test_another_owner_sees_and_undoes_nothing(self, alice):
        api, _, client = alice
        account = _account(client)
        record = _confirm(client, account, OFX2)
        bob = api.act_as(api.create_user("bob"))
        assert _send(bob, account, OFX2, step="preview").status_code == 404
        assert bob.get(f"/accounts/{account}/operations").status_code == 404
        assert bob.get(f"/accounts/{account}/operation-imports").status_code == 404
        assert bob.delete(f"/accounts/{account}/operation-imports/{record['id']}").status_code == 404

    def test_oversized_upload_is_refused(self, client):
        response = _send(client, _account(client), "huge.ofx", step="preview", data=b"OFXHEADER:100\n" + b" " * (6 << 20))
        assert response.status_code == 413

    def test_imports_are_rate_limited(self, client):
        account = _account(client)
        limiter.reset()
        limiter.enabled = True
        try:
            statuses = [_send(client, account, OFX2, step="preview").status_code for _ in range(31)]
        finally:
            limiter.enabled = False
            limiter.reset()
        assert statuses[:30] == [200] * 30
        assert statuses[30] == 429
