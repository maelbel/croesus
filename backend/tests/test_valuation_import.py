"""Importing valuation history from a spreadsheet (#174): reading CSV and XLSX in both shapes,
guessing a layout, the review, saving, undo, and that it only goes into your own accounts.

Every file here is synthetic, built in the test. XLSX files are written with openpyxl.
"""

import io
import json
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from openpyxl import Workbook

from app.core import household as households
from app.core.rate_limit import limiter
from app.modules.cashflow.models import Transaction
from app.modules.cashflow.services.ledger import LEDGER_VALUATION_NOTE
from app.modules.wealth.models import (
    Account,
    AccountType,
    Currency,
    Valuation,
    ValuationImport,
)
from app.modules.wealth.schemas.valuation_import import ValuationLayout
from app.modules.wealth.services.valuation_import.detect import detect_valuation_layout
from app.modules.wealth.services.valuation_import.sheet import read_sheet_file
from app.modules.wealth.services.valuation_import.values import read_values
from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.xlsx import XlsxError

ROWS_CSV = (
    b"Date;Account;Value;Currency\n"
    b"31/01/2026;Savings;1 000,00;EUR\n"
    b"31/01/2026;Brokerage;2 500,50;EUR\n"
    b"28/02/2026;Savings;1 100,00;EUR\n"
    b"28/02/2026;Brokerage;2 600,00;EUR\n"
)

WIDE_CSV = (
    b"Date,Savings,Brokerage\n"
    b"2026-01-31,1000.00,2500.50\n"
    b"2026-02-28,1100.00,\n"
    b"2026-03-31,1200.00,2700.00\n"
)

ROWS_LAYOUT = {
    "shape": "rows", "delimiter": ";", "decimal_mark": ",", "date_format": "dd/mm/yyyy",
    "date_column": 0, "account_column": 1, "value_column": 2, "currency_column": 3,
}
WIDE_LAYOUT = {"shape": "columns", "delimiter": ",", "decimal_mark": ".", "date_format": "yyyy-mm-dd", "date_column": 0}


def _xlsx(*sheets: tuple[str, list[list]]) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets:
        sheet = workbook.create_sheet(name)
        for row in rows:
            sheet.append(row)
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()


WIDE_XLSX = _xlsx(
    ("Notes", []),
    ("History", [
        ["My net worth"],
        ["Date", "Savings", "Brokerage"],
        [date(2026, 1, 31), 1000, 2500.5],
        [date(2026, 2, 28), 1100.004, None],
        [date(2026, 3, 31), "1 200,00", 2700],
    ]),
)


def _layout(base: dict, **changes) -> ValuationLayout:
    return ValuationLayout(**(base | changes))


# --- Reading files -----------------------------------------------------------------------------


class TestReading:
    def test_rows_shape_from_csv(self):
        layout = _layout(ROWS_LAYOUT, accounts={"Savings": 1, "Brokerage": 2})
        read = read_values(read_sheet_file(ROWS_CSV, delimiter=";"), layout, {1: "EUR", 2: "EUR"})
        assert read.labels == ["Savings", "Brokerage"]
        assert [(v.account_id, v.date, v.value) for v in read.values] == [
            (1, date(2026, 1, 31), Decimal("1000.00")),
            (2, date(2026, 1, 31), Decimal("2500.50")),
            (1, date(2026, 2, 28), Decimal("1100.00")),
            (2, date(2026, 2, 28), Decimal("2600.00")),
        ]
        assert read.rejected == [] and read.unmapped == []

    def test_columns_shape_from_csv_skips_empty_cells(self):
        layout = _layout(WIDE_LAYOUT, accounts={"Savings": 1, "Brokerage": 2})
        read = read_values(read_sheet_file(WIDE_CSV), layout, {})
        assert [(v.account_id, v.date.month, v.value) for v in read.values] == [
            (1, 1, Decimal("1000.00")), (2, 1, Decimal("2500.50")),
            (1, 2, Decimal("1100.00")),
            (1, 3, Decimal("1200.00")), (2, 3, Decimal("2700.00")),
        ]
        assert read.rejected == []

    def test_xlsx_typed_cells_text_cells_and_rounding(self):
        sheet = read_sheet_file(WIDE_XLSX)
        assert (sheet.format, sheet.sheet, sheet.sheets) == ("xlsx", "History", ["Notes", "History"])
        layout = _layout(WIDE_LAYOUT, delimiter=None, decimal_mark=",", date_format=None, skip_rows=1,
                         accounts={"Savings": 1, "Brokerage": 2})
        read = read_values(sheet, layout, {})
        by_key = {(v.account_id, v.date.month): v for v in read.values}
        assert by_key[(2, 1)].value == Decimal("2500.50")
        assert (by_key[(1, 2)].value, by_key[(1, 2)].file_value) == (Decimal("1100.00"), Decimal("1100.004"))
        assert by_key[(1, 3)].value == Decimal("1200.00")  # text, read with the decimal mark

    def test_rounding_is_half_even(self):
        data = b"Date;Account;Value\n31/01/2026;A;10,0050\n28/02/2026;A;10,0150\n"
        layout = _layout(ROWS_LAYOUT, currency_column=None, accounts={"A": 1})
        values = read_values(read_sheet_file(data, delimiter=";"), layout, {}).values
        assert [v.value for v in values] == [Decimal("10.00"), Decimal("10.02")]

    def test_unreadable_rows_are_listed_and_the_rest_still_read(self):
        data = (
            b"Date;Account;Value;Currency\n"
            b"31/01/2026;Savings;1 000,00;EUR\n"
            b"2026-02-28;Savings;1 100,00;EUR\n"
            b"31/03/2026;Savings;abc;EUR\n"
            b"30/04/2026;Savings;12 34,5;EUR\n"
            b"31/05/2026;Savings;1 300,00;USD\n"
            b"30/06/2026;;1 400,00;EUR\n"
            b"31/07/2026;Savings;1 500,00;EUR\n"
            b"31/07/2026;Savings;1 600,00;EUR\n"
        )
        layout = _layout(ROWS_LAYOUT, accounts={"Savings": 1})
        read = read_values(read_sheet_file(data, delimiter=";"), layout, {1: "EUR"})
        assert [v.date for v in read.values] == [date(2026, 1, 31)]
        assert [r.reason for r in read.rejected] == [
            "Line 3: '2026-02-28' isn't a date in dd/mm/yyyy",
            "Line 4: 'abc' isn't a value with ',' as decimal mark",
            "Line 5: '12 34,5' isn't a value with ',' as decimal mark",
            "Line 6: the value is in USD but Savings is in EUR",
            "Line 7: no account",
            "Line 8: Savings on 2026-07-31 is given more than once (lines 8 and 9)",
            "Line 9: Savings on 2026-07-31 is given more than once (lines 8 and 9)",
        ]

    def test_skipped_and_unmapped_accounts(self):
        layout = _layout(ROWS_LAYOUT, accounts={"Savings": None})
        read = read_values(read_sheet_file(ROWS_CSV, delimiter=";"), layout, {})
        assert (read.values, read.skipped, read.unmapped, read.rejected) == ([], 2, ["Brokerage"], [])

    def test_wrong_kinds_of_cells_in_xlsx(self):
        data = _xlsx(("S", [["Date", "A"], [45000, 10], [date(2026, 1, 31), date(2026, 1, 31)]]))
        layout = _layout(WIDE_LAYOUT, delimiter=None, date_format=None, accounts={"A": 1})
        with pytest.raises(ImportFileError, match="No value could be read"):
            read_values(read_sheet_file(data), layout, {})
        read = read_values(read_sheet_file(_xlsx(("S", [["Date", "A"], [45000, 10], [date(2026, 1, 31), 5]]))), layout, {})
        assert [r.reason for r in read.rejected] == ["Line 2: 45000 is a number, not a date"]

    def test_two_columns_with_the_same_name_are_refused(self):
        data = b"Date,A,A\n2026-01-31,1,2\n"
        with pytest.raises(ImportFileError, match="both named 'A'"):
            read_values(read_sheet_file(data), _layout(WIDE_LAYOUT, accounts={"A": 1}), {})

    def test_layout_rules(self):
        with pytest.raises(ValueError, match="account column and a value column"):
            ValuationLayout(shape="rows", date_column=0, value_column=1)
        with pytest.raises(ValueError, match="header row"):
            ValuationLayout(shape="columns", date_column=0, has_header=False)
        with pytest.raises(ValueError, match="one role"):
            ValuationLayout(shape="rows", date_column=0, account_column=0, value_column=1)


class TestSheets:
    def test_the_sheet_with_the_most_rows_is_read_unless_one_is_chosen(self):
        data = _xlsx(("Readme", [["My tracker"], ["Updated monthly"]]), ("Data", [["Date", "A"], ["2026-01-31", 1], ["2026-02-28", 2]]))
        assert read_sheet_file(data).sheet == "Data"
        assert read_sheet_file(data, sheet="Readme").rows == [["My tracker"], ["Updated monthly"]]

    def test_a_tie_goes_to_the_first_sheet(self):
        assert read_sheet_file(_xlsx(("One", [["a"]]), ("Two", [["b"]]))).sheet == "One"


class TestXlsxSafety:
    def test_a_formula_reads_as_its_saved_value_never_evaluated(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Date", "A"])
        sheet.append([date(2026, 1, 31), "=1+1"])
        out = io.BytesIO()
        workbook.save(out)  # openpyxl saves no computed value: the cell reads as empty
        layout = _layout(WIDE_LAYOUT, delimiter=None, date_format=None, accounts={"A": 1})
        assert read_values(read_sheet_file(out.getvalue()), layout, {}).values == []

    def test_a_zip_bomb_is_refused_before_decompressing(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("xl/workbook.xml", "<workbook/>")
            archive.writestr("xl/worksheets/sheet1.xml", "0" * (60 * 1024 * 1024))
        with pytest.raises(XlsxError, match="once uncompressed"):
            read_sheet_file(out.getvalue())

    def test_too_many_sheets(self):
        with pytest.raises(XlsxError, match="more than 20 sheets"):
            read_sheet_file(_xlsx(*[(f"S{i}", [["x"]]) for i in range(21)]))

    def test_too_many_columns(self):
        with pytest.raises(XlsxError, match="more than 200 columns"):
            read_sheet_file(_xlsx(("S", [list(range(201))])))

    def test_old_xls_and_ods_are_refused_with_a_hint(self):
        with pytest.raises(XlsxError, match=r"\.xls"):
            read_sheet_file(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 100)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as archive:
            archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        with pytest.raises(XlsxError, match=r"\.ods"):
            read_sheet_file(out.getvalue())

    def test_a_zip_that_isnt_a_workbook(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as archive:
            archive.writestr("readme.txt", "hello")
        with pytest.raises(XlsxError, match="isn't an XLSX"):
            read_sheet_file(out.getvalue())


class TestDetect:
    def test_rows_shape_from_csv(self):
        draft = detect_valuation_layout(read_sheet_file(ROWS_CSV))
        assert (draft.shape, draft.delimiter, draft.decimal_mark, draft.date_format) == ("rows", ";", ",", "dd/mm/yyyy")
        assert (draft.has_header, draft.date_column, draft.account_column, draft.value_column, draft.currency_column) == (
            True, 0, 1, 2, 3,
        )

    def test_columns_shape_from_csv(self):
        draft = detect_valuation_layout(read_sheet_file(WIDE_CSV))
        assert (draft.shape, draft.delimiter, draft.decimal_mark, draft.date_format, draft.date_column) == (
            "columns", ",", ".", "yyyy-mm-dd", 0,
        )

    def test_columns_shape_from_xlsx_below_a_title(self):
        draft = detect_valuation_layout(read_sheet_file(WIDE_XLSX))
        assert (draft.shape, draft.skip_rows, draft.has_header, draft.date_column, draft.date_format) == (
            "columns", 1, True, 0, None,
        )

    def test_a_whole_number_column_has_no_say_in_the_decimal_mark(self):
        # An id column reads with either mark; the values decide.
        data = b"Date,Account,Value,Id\n2026-01-31,Savings,1000.50,1\n2026-02-28,Savings,1100.25,2\n"
        draft = detect_valuation_layout(read_sheet_file(data))
        assert (draft.shape, draft.decimal_mark, draft.value_column) == ("rows", ".", 2)


class TestDetectWithTypos:
    def test_one_bad_value_or_date_doesnt_defeat_the_guess(self):
        data = ROWS_CSV + b"31/03/2026;Savings;abc;EUR\n2026-04-30;Savings;1 300,00;EUR\n"
        draft = detect_valuation_layout(read_sheet_file(data))
        assert (draft.shape, draft.decimal_mark, draft.date_format, draft.account_column, draft.value_column) == (
            "rows", ",", "dd/mm/yyyy", 1, 2,
        )

    def test_a_mostly_text_column_isnt_taken_for_values(self):
        data = b"Date;Account;Value\n31/01/2026;A;1\n28/02/2026;B;2\n31/03/2026;C;x\n30/04/2026;D;y\n"
        draft = detect_valuation_layout(read_sheet_file(data))
        assert draft.shape is None


# --- Through the API ---------------------------------------------------------------------------


@pytest.fixture
def you(api):
    user = api.create_user("you")
    client = api.act_as(user)
    ids = SimpleNamespace(
        savings=_account(client, "Savings", "regulated_savings"),
        brokerage=_account(client, "Brokerage", "brokerage"),
    )
    return SimpleNamespace(api=api, user=user, client=client, ids=ids)


def _account(client, name: str, type_: str, currency: str = "EUR") -> int:
    response = client.post("/accounts", json={"name": name, "type": type_, "currency": currency})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _valuation(client, account: int, day: str, value: str, note: str | None = None) -> int:
    response = client.post("/valuations", json={"account_id": account, "date": day, "value": value, "note": note})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _values(client, account: int) -> list[tuple[str, str, str | None]]:
    rows = client.get("/valuations", params={"account_id": account}).json()
    return sorted((row["date"], row["value"], row["note"]) for row in rows)


def _form(base: dict, ids, **changes) -> dict:
    accounts = {"Savings": ids.savings, "Brokerage": ids.brokerage}
    return {"layout": json.dumps(base | {"accounts": accounts} | changes)}


def _send(client, step: str = "", *, data: bytes = ROWS_CSV, name: str = "history.csv", form: dict):
    path = "/valuation-imports" + (f"/{step}" if step else "")
    return client.post(path, data=form, files={"file": (name, data)})


def _preview(client, form: dict, **kwargs) -> dict:
    response = _send(client, "preview", form=form, **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def _confirm(client, form: dict, **kwargs) -> dict:
    response = _send(client, form=form, **kwargs)
    assert response.status_code == 201, response.text
    return response.json()


class TestInspect:
    def test_csv(self, you):
        response = you.client.post("/valuation-imports/inspect", files={"file": ("history.csv", ROWS_CSV)})
        assert response.status_code == 200, response.text
        body = response.json()
        assert (body["format"], body["column_count"], body["detected"]["shape"]) == ("csv", 4, "rows")
        assert body["rows"][1] == ["31/01/2026", "Savings", "1 000,00", "EUR"]
        assert [a["name"] for a in body["accounts"]] == ["Brokerage", "Savings"]

    def test_xlsx_with_sheet_choice(self, you):
        files = {"file": ("history.xlsx", WIDE_XLSX)}
        body = you.client.post("/valuation-imports/inspect", files=files).json()
        assert (body["format"], body["sheets"], body["sheet"]) == ("xlsx", ["Notes", "History"], "History")
        assert body["rows"][2] == ["2026-01-31", "1000", "2500.5"]
        body = you.client.post("/valuation-imports/inspect", files=files, data={"sheet": "Notes"}).json()
        assert (body["sheet"], body["rows"]) == ("Notes", [])

    def test_saved_layout_comes_back_for_the_next_file(self, you):
        _confirm(you.client, _form(ROWS_LAYOUT, you.ids))
        body = you.client.post("/valuation-imports/inspect", files={"file": ("history.csv", ROWS_CSV)}).json()
        assert body["saved_layout_fits"] is True
        assert body["saved_layout"]["accounts"] == {"Savings": you.ids.savings, "Brokerage": you.ids.brokerage}


class TestPreviewAndSave:
    def test_both_shapes_import(self, you):
        saved = _confirm(you.client, _form(ROWS_LAYOUT, you.ids))
        assert (saved["added_count"], saved["format"], saved["account_ids"]) == (4, "csv", sorted(vars(you.ids).values()))
        assert _values(you.client, you.ids.brokerage) == [
            ("2026-01-31", "2500.50", "Imported from a spreadsheet"),
            ("2026-02-28", "2600.00", "Imported from a spreadsheet"),
        ]

        wide = _form(WIDE_LAYOUT, you.ids, delimiter=None, decimal_mark=",", date_format=None, skip_rows=1)
        saved = _confirm(you.client, wide, data=WIDE_XLSX, name="history.xlsx")
        # Jan and Feb are already there with the same values; Feb's 1100.004 rounds to 1100.00.
        assert (saved["format"], saved["added_count"], saved["unchanged_count"]) == ("xlsx", 2, 3)
        assert [v[:2] for v in _values(you.client, you.ids.savings)] == [
            ("2026-01-31", "1000.00"), ("2026-02-28", "1100.00"), ("2026-03-31", "1200.00"),
        ]

    def test_existing_values_show_as_updates_and_the_switch_keeps_them(self, you):
        _valuation(you.client, you.ids.savings, "2026-01-31", "900.00", note="my note")
        _valuation(you.client, you.ids.savings, "2026-02-28", "1100.00")
        preview = _preview(you.client, _form(ROWS_LAYOUT, you.ids))
        by_day = {(v["account_id"], v["date"]): v for v in preview["values"]}
        assert by_day[(you.ids.savings, "2026-01-31")].items() >= {"status": "changed", "previous_value": "900.00", "value": "1000.00"}.items()
        assert by_day[(you.ids.savings, "2026-02-28")]["status"] == "unchanged"
        assert (preview["added_count"], preview["changed_count"], preview["unchanged_count"]) == (2, 1, 1)

        kept = _preview(you.client, _form(ROWS_LAYOUT, you.ids) | {"update_existing": "false"})
        assert (kept["changed_count"], kept["skipped_count"]) == (0, 1)
        _confirm(you.client, _form(ROWS_LAYOUT, you.ids) | {"update_existing": "false"})
        assert _values(you.client, you.ids.savings)[0] == ("2026-01-31", "900.00", "my note")

    def test_an_update_keeps_the_entrys_note(self, you):
        _valuation(you.client, you.ids.savings, "2026-01-31", "900.00", note="my note")
        _confirm(you.client, _form(ROWS_LAYOUT, you.ids))
        assert _values(you.client, you.ids.savings)[0] == ("2026-01-31", "1000.00", "my note")

    def test_rejected_rows_are_listed_and_the_rest_import(self, you):
        data = ROWS_CSV + b"31/03/2026;Savings;oops;EUR\n"
        preview = _preview(you.client, _form(ROWS_LAYOUT, you.ids), data=data)
        assert (preview["added_count"], preview["rejected"]) == (
            4, [{"reason": "Line 6: 'oops' isn't a value with ',' as decimal mark"}],
        )
        assert _confirm(you.client, _form(ROWS_LAYOUT, you.ids), data=data)["rejected_count"] == 1

    def test_unmapped_names_must_be_mapped_or_skipped_before_saving(self, you):
        form = {"layout": json.dumps(ROWS_LAYOUT | {"accounts": {"Savings": you.ids.savings}})}
        assert _preview(you.client, form)["unmapped"] == ["Brokerage"]
        response = _send(you.client, form=form)
        assert (response.status_code, response.json()["detail"]) == (422, "Choose an account, or skip, for 'Brokerage'.")
        form = {"layout": json.dumps(ROWS_LAYOUT | {"accounts": {"Savings": you.ids.savings, "Brokerage": None}})}
        saved = _confirm(you.client, form)
        assert (saved["added_count"], saved["skipped_count"], saved["account_ids"]) == (2, 2, [you.ids.savings])

    def test_a_csv_needs_its_separator_and_date_format(self, you):
        response = _send(you.client, "preview", form=_form(ROWS_LAYOUT, you.ids, date_format=None))
        assert (response.status_code, response.json()["detail"]) == (
            422, "This is a CSV file: choose the format its dates are written in.",
        )

    def test_currency_must_match_the_account(self, you):
        usd = _account(you.client, "Dollars", "checking", "USD")
        form = {"layout": json.dumps(ROWS_LAYOUT | {"accounts": {"Savings": usd, "Brokerage": None}})}
        preview = _preview(you.client, form)
        assert preview["added_count"] == 0
        assert preview["rejected"][0] == {"reason": "Line 2: the value is in EUR but Savings is in USD"}


class TestComputedValuations:
    def test_a_holdings_value_of_the_day_is_replaced_not_edited_and_comes_back_on_undo(self, you):
        today = datetime.now(UTC).date().isoformat()
        you.client.post("/assets", json={"account_id": you.ids.brokerage, "name": "Fund", "asset_class": "etf",
                                         "quantity": "10", "unit_cost": "50"})
        assert _values(you.client, you.ids.brokerage) == [(today, "500.00", "Auto-calculated from holdings")]
        data = f"Date,Brokerage\n{today},650\n".encode()
        form = {"layout": json.dumps(WIDE_LAYOUT | {"accounts": {"Brokerage": you.ids.brokerage}})}
        preview = _preview(you.client, form, data=data)
        assert preview["values"][0].items() >= {"status": "added", "replaces_computed": "500.00", "previous_value": None}.items()
        saved = _confirm(you.client, form, data=data)
        assert _values(you.client, you.ids.brokerage) == [
            (today, "500.00", "Auto-calculated from holdings"),
            (today, "650.00", "Imported from a spreadsheet"),
        ]
        assert you.client.get("/dashboard/net-worth").status_code == 200
        assert you.client.delete(f"/valuation-imports/{saved['id']}").status_code == 204
        assert _values(you.client, you.ids.brokerage) == [(today, "500.00", "Auto-calculated from holdings")]

    def test_the_same_figure_as_the_calculated_one_is_unchanged_and_not_written(self, you):
        # An export read back (#175) gives Croesus's own calculated values: they stay calculated.
        today = datetime.now(UTC).date().isoformat()
        you.client.post("/assets", json={"account_id": you.ids.brokerage, "name": "Fund", "asset_class": "etf",
                                         "quantity": "10", "unit_cost": "50"})
        data = f"Date,Brokerage\n{today},500.00\n".encode()
        form = {"layout": json.dumps(WIDE_LAYOUT | {"accounts": {"Brokerage": you.ids.brokerage}})}
        preview = _preview(you.client, form, data=data)
        assert (preview["unchanged_count"], preview["added_count"]) == (1, 0)
        assert preview["values"][0].items() >= {"status": "unchanged", "previous_value": "500.00",
                                                "replaces_computed": None}.items()
        _confirm(you.client, form, data=data)
        assert _values(you.client, you.ids.brokerage) == [(today, "500.00", "Auto-calculated from holdings")]

    def test_a_ledger_value_gives_way_to_the_import_and_comes_back_on_undo(self, you):
        checking = _account(you.client, "Checking", "checking")
        with you.api.session_factory() as db:
            db.add(Transaction(user_id=you.user.id, account_id=checking, date=date(2026, 2, 10), amount=Decimal(-30),
                               label="Groceries", dedup_key="groceries"))
            db.commit()
        _valuation(you.client, checking, "2026-01-31", "300.00")
        derived = ("2026-02-10", "270.00", LEDGER_VALUATION_NOTE)
        assert derived in _values(you.client, checking)

        data = b"Date,Checking\n2026-02-10,280\n"
        form = {"layout": json.dumps(WIDE_LAYOUT | {"accounts": {"Checking": checking}})}
        saved = _confirm(you.client, form, data=data)
        assert ("2026-02-10", "280.00", "Imported from a spreadsheet") in _values(you.client, checking)
        assert derived not in _values(you.client, checking)
        you.client.delete(f"/valuation-imports/{saved['id']}")
        assert derived in _values(you.client, checking)


class TestUndo:
    def test_undo_removes_exactly_what_the_import_created_or_updated(self, you):
        untouched = _valuation(you.client, you.ids.savings, "2025-12-31", "800.00")
        _valuation(you.client, you.ids.savings, "2026-01-31", "900.00", note="my note")
        before = {account: _values(you.client, account) for account in vars(you.ids).values()}
        saved = _confirm(you.client, _form(ROWS_LAYOUT, you.ids))
        assert (saved["added_count"], saved["changed_count"]) == (3, 1)
        # Edited since: undo still puts the value back.
        january = next(r for r in you.client.get("/valuations").json() if r["date"] == "2026-01-31")
        you.client.patch(f"/valuations/{january['id']}", json={"value": "950.00"})

        assert you.client.delete(f"/valuation-imports/{saved['id']}").status_code == 204
        assert {account: _values(you.client, account) for account in vars(you.ids).values()} == before
        assert any(r["id"] == untouched for r in you.client.get("/valuations").json())
        (record,) = you.client.get("/valuation-imports").json()
        assert (record["undone_at"] is not None, record["can_undo"]) == (True, False)
        assert you.client.delete(f"/valuation-imports/{saved['id']}").status_code == 409

    def test_a_later_import_into_the_same_accounts_must_be_undone_first(self, you):
        first = _confirm(you.client, _form(ROWS_LAYOUT, you.ids))
        only_brokerage = {"layout": json.dumps(ROWS_LAYOUT | {"accounts": {"Savings": None, "Brokerage": you.ids.brokerage}})}
        second = _confirm(you.client, only_brokerage, data=ROWS_CSV.replace(b"2 600,00", b"2 650,00"))
        response = you.client.delete(f"/valuation-imports/{first['id']}")
        assert response.status_code == 409
        assert you.client.delete(f"/valuation-imports/{second['id']}").status_code == 204
        assert you.client.delete(f"/valuation-imports/{first['id']}").status_code == 204

    def test_an_import_into_other_accounts_doesnt_block_undo(self, you):
        savings_only = {"layout": json.dumps(ROWS_LAYOUT | {"accounts": {"Savings": you.ids.savings, "Brokerage": None}})}
        brokerage_only = {"layout": json.dumps(ROWS_LAYOUT | {"accounts": {"Savings": None, "Brokerage": you.ids.brokerage}})}
        first = _confirm(you.client, savings_only)
        _confirm(you.client, brokerage_only)
        assert you.client.delete(f"/valuation-imports/{first['id']}").status_code == 204

    def test_only_within_30_days(self, you):
        saved = _confirm(you.client, _form(ROWS_LAYOUT, you.ids))
        with you.api.session_factory() as db:
            db.get(ValuationImport, saved["id"]).imported_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=31)
            db.commit()
        assert you.client.delete(f"/valuation-imports/{saved['id']}").status_code == 409


class TestOnlyYourOwnAccounts:
    @pytest.fixture
    def home(self, h):
        alex, bea = h.user("alex", "Alex"), h.user("bea", "Bea")
        with h.db() as db:
            invite = households.create_invite(db, db.get(households.User, alex.id)).invite
            households.redeem_invite(db, invite, db.get(households.User, bea.id))
            mine = Account(user_id=alex.id, name="Savings", type=AccountType.REGULATED_SAVINGS, currency=Currency.EUR)
            theirs = Account(user_id=bea.id, name="Brokerage", type=AccountType.BROKERAGE, currency=Currency.EUR,
                             shared=True)
            db.add_all([mine, theirs])
            db.commit()
            ids = SimpleNamespace(savings=mine.id, brokerage=theirs.id)
        return SimpleNamespace(h=h, alex=alex, bea=bea, ids=ids)

    def _post(self, home, step: str, form: dict | None = None, who=None):
        path = "/valuation-imports" + (f"/{step}" if step else "")
        who = who or home.alex
        return home.h.http.post(path, data=form or {}, files={"file": ("h.csv", ROWS_CSV)}, headers=who.headers)

    def test_another_members_shared_account_isnt_offered(self, home):
        # Alex sees it in the Household view, but not as somewhere to import into.
        listed = home.h.http.get("/accounts", params={"scope": "household"}, headers=home.alex.headers).json()
        assert home.ids.brokerage in [a["id"] for a in listed]
        body = self._post(home, "inspect").json()
        assert [a["id"] for a in body["accounts"]] == [home.ids.savings]

    @pytest.mark.parametrize("step", ["preview", ""])
    def test_and_the_api_refuses_it(self, home, step):
        response = self._post(home, step, _form(ROWS_LAYOUT, home.ids))
        assert (response.status_code, response.json()["detail"]) == (404, "Account not found")
        with home.h.db() as db:
            assert db.query(Valuation).count() == 0

    def test_another_users_import_cant_be_seen_or_undone(self, home):
        mine = {"layout": json.dumps(ROWS_LAYOUT | {"accounts": {"Savings": home.ids.savings, "Brokerage": None}})}
        saved = self._post(home, "", mine).json()
        assert home.h.http.get("/valuation-imports", headers=home.bea.headers).json() == []
        response = home.h.http.delete(f"/valuation-imports/{saved['id']}", headers=home.bea.headers)
        assert response.status_code == 404


def test_imports_are_rate_limited(you):
    limiter.enabled = True
    limiter.reset()
    try:
        codes = [
            you.client.post("/valuation-imports/inspect", files={"file": ("h.csv", ROWS_CSV)}).status_code
            for _ in range(31)
        ]
    finally:
        limiter.enabled = False
    assert codes[-1] == 429
