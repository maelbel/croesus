import csv
import io

import pytest

from app.core.csv_safety import safe_csv_cell


@pytest.mark.parametrize(
    "value",
    [
        '=HYPERLINK("http://evil.example","click")',
        "+33 6 00 00 00 00",
        "-2+3",
        "@SUM(A1:A2)",
        "\t=1+1",
        "\r=1+1",
    ],
)
def test_formula_triggers_are_neutralised(value):
    assert safe_csv_cell(value) == f"'{value}"


@pytest.mark.parametrize("value", ["CB CAFÉ DU MARCHÉ", "VIR SALAIRE", "", "1 234,56", "a=b", "Loyer - mars"])
def test_ordinary_text_is_unchanged(value):
    assert safe_csv_cell(value) == value


def test_neutralised_cells_round_trip_through_csv():
    out = io.StringIO()
    csv.writer(out).writerow([safe_csv_cell('=cmd|"/c calc"!A1'), safe_csv_cell("Boulangerie")])

    assert next(csv.reader(io.StringIO(out.getvalue()))) == ["'=cmd|\"/c calc\"!A1", "Boulangerie"]
