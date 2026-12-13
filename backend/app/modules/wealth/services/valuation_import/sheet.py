"""A valuations spreadsheet, CSV or XLSX, read into one grid of cells, so everything after it
(guessing a layout, reading values, the preview) is the same for both formats.

The format is told from the content, not the name: an XLSX is a ZIP holding xl/workbook.xml. An
old .xls or an .ods file is refused with a hint. Everything else is read as CSV, whose cells are
text (an empty cell is None, as in XLSX).
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal

from app.platform.file_import.csv import (
    INSPECT_ROWS,
    MAX_CELL_PREVIEW,
    decode_csv,
    guess_delimiter,
    split_rows,
)
from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.xlsx import (
    MAX_COLUMNS,
    MAX_ROWS,
    Cell,
    is_xlsx,
    read_sheet,
    refuse_other_spreadsheets,
    sheet_names,
)


@dataclass
class Sheet:
    format: Literal["csv", "xlsx"]
    rows: list[list[Cell]]
    sheet: str | None = None  # XLSX: the sheet read
    sheets: list[str] = field(default_factory=list)  # XLSX: every sheet
    delimiter: str | None = None  # CSV: the separator the rows were split with


def read_sheet_file(data: bytes, *, sheet: str | None = None, delimiter: str | None = None) -> Sheet:
    """The file as a grid. `sheet` picks an XLSX sheet (the first with a value by default);
    `delimiter` splits a CSV file (guessed by default)."""
    if is_xlsx(data):
        names = sheet_names(data)
        name, rows = read_sheet(data, sheet if sheet in names else None)
        return Sheet(format="xlsx", rows=rows, sheet=name, sheets=names)
    refuse_other_spreadsheets(data)
    text = decode_csv(data)
    delimiter = delimiter or guess_delimiter(text)
    rows = [[cell.strip() or None for cell in row] for row in split_rows(text, delimiter)]
    if len(rows) > MAX_ROWS + 50:
        raise ImportFileError(f"The file has more than {MAX_ROWS:,} rows.")
    if any(len(row) > MAX_COLUMNS for row in rows):
        raise ImportFileError(f"The file has more than {MAX_COLUMNS} columns.")
    return Sheet(format="csv", rows=rows, delimiter=delimiter)


def cell_text(cell: Cell) -> str:
    """A cell as the user would read it: a date as YYYY-MM-DD, a number without exponent."""
    if cell is None:
        return ""
    if isinstance(cell, date):
        return cell.isoformat()
    if isinstance(cell, Decimal):
        return format(cell, "f")
    return cell


def preview_rows(sheet: Sheet) -> list[list[str]]:
    return [[cell_text(cell)[:MAX_CELL_PREVIEW] for cell in row] for row in sheet.rows[:INSPECT_ROWS]]
