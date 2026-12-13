"""CSV parsing with a layout, layout detection, and refusing wrong settings instead of misreading.
Fixtures are synthetic: see tests/fixtures/csv/README.md."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.modules.cashflow.schemas.csv import CsvLayout
from app.modules.cashflow.services.csv_import import (
    CsvError,
    decode_csv,
    detect_layout,
    parse_amount,
    parse_date,
    read_csv,
)

FIXTURES = Path(__file__).parent / "fixtures" / "csv"
TODAY = date(2026, 6, 1)
REAL_EXPORTS = sorted(p for p in (FIXTURES / "real").glob("*.csv") if p.with_suffix(".json").exists())

FR_DEBIT_CREDIT = CsvLayout(
    delimiter=";",
    decimal_mark=",",
    date_format="dd/mm/yyyy",
    skip_rows=3,
    date_column=0,
    label_columns=[1],
    debit_column=2,
    credit_column=3,
    balance_column=4,
)
FR_SIGNED = CsvLayout(
    delimiter=";", decimal_mark=",", date_format="dd/mm/yyyy", date_column=0, label_columns=[1], amount_column=2
)
EN_COMMA = CsvLayout(
    delimiter=",",
    decimal_mark=".",
    date_format="yyyy-mm-dd",
    date_column=0,
    label_columns=[1],
    amount_column=2,
    balance_column=3,
)


def _read(name: str, layout: CsvLayout):
    return read_csv((FIXTURES / name).read_bytes(), layout, today=TODAY)


class TestFrenchExports:
    def test_debit_credit_columns_preamble_and_balance(self):
        statement = _read("bank_e_fr_debit_credit.csv", FR_DEBIT_CREDIT)

        assert statement.format == "csv"
        assert [(t.date, t.amount, t.label) for t in statement.transactions] == [
            (date(2026, 3, 5), Decimal("-12.30"), "CB BOULANGERIE"),
            (date(2026, 3, 3), Decimal("2150.00"), "VIR SALAIRE MARS"),
            (date(2026, 3, 2), Decimal("-89.90"), "PRLV SEPA ÉLECTRICITÉ & GAZ"),
            (date(2026, 3, 1), Decimal("-42.50"), "CB CAFÉ DU MARCHÉ"),
        ]
        assert statement.rejected == []
        # Newest-first file: the end-of-day balance is the first row of the latest day.
        assert (statement.balance, statement.balance_date) == (Decimal("3105.30"), date(2026, 3, 5))

    def test_signed_amounts_with_euro_sign_narrow_spaces_and_quoted_separators(self):
        statement = _read("bank_f_fr_signed.csv", FR_SIGNED)

        assert [(t.amount, t.label) for t in statement.transactions] == [
            (Decimal("-3.20"), "CB COFFEE SHOP; PARIS"),
            (Decimal("-3.20"), "CB COFFEE SHOP; PARIS"),
            (Decimal("150.00"), "VIR INTERNE EPARGNE"),
            (Decimal("-1234.56"), "PRLV LOYER"),
        ]
        assert statement.balance is None


def test_english_export_with_comma_thousands_and_oldest_first_balance():
    statement = _read("bank_g_en_comma.csv", EN_COMMA)

    assert [t.amount for t in statement.transactions] == [Decimal("-64.00"), Decimal("-950.00"), Decimal("2000.00")]
    assert [t.label for t in statement.transactions] == ["SUPERMARKET, HIGH ST", "RENT", "SALARY, MARCH"]
    assert (statement.balance, statement.balance_date) == (Decimal("3036.00"), date(2026, 3, 20))


@pytest.mark.parametrize(
    ("name", "expected"),
    [("bank_e_fr_debit_credit.csv", FR_DEBIT_CREDIT), ("bank_f_fr_signed.csv", FR_SIGNED), ("bank_g_en_comma.csv", EN_COMMA)],
)
def test_detection_guesses_the_whole_layout(name, expected):
    draft = detect_layout(decode_csv((FIXTURES / name).read_bytes()), today=TODAY)
    assert CsvLayout(**draft.model_dump()) == expected


def test_a_broker_export_with_six_decimal_amounts_is_detected_and_read():
    data = (FIXTURES / "bank_h_broker_decimals.csv").read_bytes()
    draft = detect_layout(decode_csv(data), today=TODAY)
    assert (draft.delimiter, draft.decimal_mark, draft.date_format) == (",", ".", "yyyy-mm-dd")
    assert draft.amount_column == 4

    statement = read_csv(data, CsvLayout(**draft.model_dump()), today=TODAY)
    assert statement.rejected == []
    assert [t.amount for t in statement.transactions] == [
        Decimal("300.00"), Decimal("-4.35"), Decimal("-150.00"), Decimal("0.13"),
    ]
    assert statement.transactions[2].label == "Achat, ordre programmé"


@pytest.mark.parametrize("path", REAL_EXPORTS, ids=lambda p: p.name)
def test_real_exports_read_every_row(path):
    layout = CsvLayout.model_validate(json.loads(path.with_suffix(".json").read_text(encoding="utf-8")))
    statement = read_csv(path.read_bytes(), layout)
    assert statement.transactions
    assert statement.rejected == []


class TestAmounts:
    @pytest.mark.parametrize(
        ("raw", "mark", "expected"),
        [
            ("1 234,56", ",", "1234.56"),
            ("1 234,56", ",", "1234.56"),
            ("1 234,56", ",", "1234.56"),
            ("1.234,56", ",", "1234.56"),
            ("-12,5", ",", "-12.50"),
            ("12,50-", ",", "-12.50"),
            ("(12,50)", ",", "-12.50"),
            ("+3,20 €", ",", "3.20"),
            ("EUR 7", ",", "7.00"),
            ("1,234.56", ".", "1234.56"),
            ("1234", ".", "1234.00"),
            # More decimals than cents, as some brokers write amounts: rounded to the cent, half up.
            ("10.000000", ".", "10.00"),
            ("-150.004999", ".", "-150.00"),
            ("0.125", ".", "0.13"),
            ("-4.3555", ".", "-4.36"),
            ("1234.567", ".", "1234.57"),
            ("1,234.567", ".", "1234.57"),
            ("12,345678", ",", "12.35"),
            ("1 234,5678", ",", "1234.57"),
        ],
    )
    def test_accepted_formats(self, raw, mark, expected):
        assert parse_amount(raw, mark) == Decimal(expected)

    @pytest.mark.parametrize(
        ("raw", "mark"),
        [
            ("12,50", "."),  # a decimal comma read with "." would otherwise become 1250
            ("1.234,56", "."),
            ("1,234", ","),  # 3 decimals: a thousands group read with the wrong mark
            ("12,345", ","),
            ("1.234", "."),  # same, the other way round
            ("1.000", "."),
            ("12.345.678", "."),
            ("10.000000", ","),  # extra decimals don't make a wrong mark readable
            ("12.3.4", "."),
            ("abc", ","),
            ("", ","),
            ("EUR", ","),  # nothing left once the currency is taken off
            ("-", ","),
        ],
    )
    def test_ambiguous_or_wrong_formats_are_refused(self, raw, mark):
        with pytest.raises(ValueError):
            parse_amount(raw, mark)


class TestDates:
    def test_formats(self):
        assert parse_date("05/03/2026", "dd/mm/yyyy", TODAY) == date(2026, 3, 5)
        assert parse_date("2026-03-05", "yyyy-mm-dd", TODAY) == date(2026, 3, 5)
        assert parse_date("05.03.2026 10:42", "dd.mm.yyyy", TODAY) == date(2026, 3, 5)
        assert parse_date("05/03/26", "dd/mm/yy", TODAY) == date(2026, 3, 5)
        assert parse_date("03/05/2026", "mm/dd/yyyy", TODAY) == date(2026, 3, 5)

    def test_wrong_format_and_implausible_years_are_refused(self):
        with pytest.raises(ValueError, match="isn't a date in mm/dd/yyyy"):
            parse_date("15/03/2026", "mm/dd/yyyy", TODAY)
        with pytest.raises(ValueError, match="too far from today"):
            parse_date("05/03/1926", "dd/mm/yyyy", TODAY)


class TestWrongSettings:
    def test_a_wrong_decimal_mark_fails_instead_of_misreading(self):
        layout = FR_SIGNED.model_copy(update={"decimal_mark": "."})
        with pytest.raises(CsvError, match=r"No row could be read with these settings\. Line 2: '-3,20 €' isn't an amount"):
            _read("bank_f_fr_signed.csv", layout)

    def test_a_wrong_date_format_fails(self):
        layout = EN_COMMA.model_copy(update={"date_format": "dd/mm/yyyy"})
        with pytest.raises(CsvError, match="isn't a date in dd/mm/yyyy"):
            _read("bank_g_en_comma.csv", layout)

    def test_a_wrong_separator_fails(self):
        layout = FR_SIGNED.model_copy(update={"delimiter": ","})
        with pytest.raises(CsvError, match="columns, the layout needs 3"):
            _read("bank_f_fr_signed.csv", layout)

    def test_lines_that_dont_fit_are_rejected_not_misread(self):
        # Forgetting to skip the account info lines: they and the header are rejected one by one,
        # and the real rows are still read correctly.
        statement = _read("bank_e_fr_debit_credit.csv", FR_DEBIT_CREDIT.model_copy(update={"skip_rows": 0}))

        assert len(statement.transactions) == 4
        assert [r.index for r in statement.rejected] == [2, 4]
        assert statement.rejected[0].reason == "only 2 columns, the layout needs 5"
        assert statement.rejected[1].reason == "'Date' isn't a date in dd/mm/yyyy"

    def test_bad_rows_are_rejected_one_by_one_with_their_line(self):
        data = "Date;Libellé;Montant\n05/03/2026;OK;-1,00\n31/02/2026;BAD DATE;-1,00\n06/03/2026;BAD AMOUNT;1.5.0\n07/03/2026;;2,00\n"
        statement = read_csv(data.encode(), FR_SIGNED, today=TODAY)

        assert [t.label for t in statement.transactions] == ["OK"]
        assert [(r.index, r.reason) for r in statement.rejected] == [
            (3, "'31/02/2026' isn't a date in dd/mm/yyyy"),
            (4, "'1.5.0' isn't an amount with ',' as decimal mark"),
            (5, "missing label"),
        ]

    def test_debit_and_credit_both_filled_is_rejected(self):
        layout = FR_DEBIT_CREDIT.model_copy(update={"skip_rows": 0, "balance_column": None})
        data = "Date;Libellé;Débit;Crédit\n05/03/2026;BOTH;1,00;2,00\n06/03/2026;OK;;2,00\n07/03/2026;NONE;;\n"
        statement = read_csv(data.encode(), layout, today=TODAY)

        assert [(t.label, t.amount) for t in statement.transactions] == [("OK", Decimal("2.00"))]
        assert [r.reason for r in statement.rejected] == ["both a debit and a credit", "no debit or credit"]


class TestFileChecks:
    def test_binary_files_are_refused(self):
        with pytest.raises(CsvError, match="doesn't look like a CSV"):
            read_csv(b"%PDF-1.7\x00\x01binary", FR_SIGNED)

    def test_empty_and_header_only_files(self):
        with pytest.raises(CsvError, match="empty"):
            read_csv(b"  \n", FR_SIGNED)
        with pytest.raises(CsvError, match="no data rows"):
            read_csv("Date;Libellé;Montant\n".encode(), FR_SIGNED)

    def test_too_many_rows(self):
        data = "Date;Libellé;Montant\n" + "05/03/2026;X;-1,00\n" * 20_001
        with pytest.raises(CsvError, match="more than 20,000 rows"):
            read_csv(data.encode(), FR_SIGNED)


class TestLayoutValidation:
    def test_amount_or_debit_credit_not_both(self):
        with pytest.raises(ValidationError, match="either one amount column"):
            CsvLayout(**{**FR_SIGNED.model_dump(), "debit_column": 3, "credit_column": 4})
        with pytest.raises(ValidationError, match="either one amount column"):
            CsvLayout(**{**FR_SIGNED.model_dump(), "amount_column": None})
        with pytest.raises(ValidationError, match="both a debit and a credit"):
            CsvLayout(**{**FR_SIGNED.model_dump(), "amount_column": None, "debit_column": 2})

    def test_a_column_has_one_role(self):
        with pytest.raises(ValidationError, match="one role"):
            CsvLayout(**{**FR_SIGNED.model_dump(), "label_columns": [1, 2]})
