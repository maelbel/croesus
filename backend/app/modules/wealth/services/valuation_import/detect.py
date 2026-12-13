"""A best-effort guess at how to read a valuations spreadsheet, from its first lines. Anything
uncertain is left empty for the user to choose.

The table starts at the first line as wide as most lines. Its date column is the one whose cells
mostly read as dates (real date cells, or text in one date format). The other columns are numeric
(most cells read as a number with one decimal mark) or text. "Mostly", as a spreadsheet kept by
hand has the odd typo: the guess survives it, and reading rejects that cell with its reason. Text columns beside a numeric one
suggest one row per value (the text is the account, unless its header or its values say it's a
currency); numeric columns only suggest one column per account.
"""

import re
from datetime import date
from decimal import Decimal
from typing import get_args

from app.modules.wealth.schemas.valuation_import import ValuationLayoutDraft
from app.modules.wealth.services.valuation_import.sheet import Sheet
from app.platform.file_import.csv import (
    INSPECT_ROWS,
    DateFormat,
    parse_date,
    parse_number,
)
from app.platform.file_import.xlsx import Cell

_CURRENCY_HEADERS = ("currency", "devise", "monnaie", "ccy")
_CURRENCY_CODE = re.compile(r"^[A-Z]{3}$")


def _filled(values: list[Cell]) -> list[Cell]:
    return [value for value in values if value is not None]


MOSTLY = 0.8  # a hand-kept spreadsheet has the odd typo: it's rejected later, with its reason


def _reads(parse, text: str) -> bool:
    try:
        parse(text)
    except ValueError:
        return False
    return True


def _mostly(filled: list[Cell], typed: type, parse) -> bool:
    """Whether most of the cells are `typed` cells, or text that `parse` reads."""
    hits = sum(isinstance(value, typed) or (isinstance(value, str) and _reads(parse, value)) for value in filled)
    return hits >= MOSTLY * len(filled)


def _date_format(values: list[Cell]) -> tuple[bool, DateFormat | None]:
    """Whether the column mostly holds dates, and the format of those written as text."""
    filled = _filled(values)
    if not filled:
        return False, None
    if not any(isinstance(value, str) for value in filled):
        return _mostly(filled, date, lambda _: None), None
    for date_format in get_args(DateFormat):
        if _mostly(filled, date, lambda text, f=date_format: parse_date(text, f)):
            return True, date_format
    return False, None


def _decimal_mark(values: list[Cell]) -> tuple[bool, str | None]:
    """Whether the column mostly holds numbers, and the decimal mark of those written as text."""
    filled = _filled(values)
    if not filled:
        return False, None
    if not any(isinstance(value, str) for value in filled):
        return _mostly(filled, Decimal, lambda _: None), None
    reads = [mark for mark in (",", ".") if _mostly(filled, Decimal, lambda text, m=mark: parse_number(text, m))]
    # Whole numbers (an id column) read either way: numeric, but no say in the decimal mark.
    return bool(reads), reads[0] if len(reads) == 1 else None


def _is_currency(header: Cell, values: list[Cell]) -> bool:
    if isinstance(header, str) and header.strip().casefold() in _CURRENCY_HEADERS:
        return True
    filled = _filled(values)
    return bool(filled) and all(isinstance(value, str) and _CURRENCY_CODE.match(value.strip()) for value in filled)


def detect_valuation_layout(sheet: Sheet) -> ValuationLayoutDraft:
    draft = ValuationLayoutDraft(delimiter=sheet.delimiter)
    rows = sheet.rows[: INSPECT_ROWS * 2]
    widths = [len(row) for row in rows if any(cell is not None for cell in row)]
    if not widths:
        return draft
    modal = max(set(widths), key=widths.count)
    draft.skip_rows = next(i for i, row in enumerate(rows) if len(row) == modal)
    table = rows[draft.skip_rows :]
    columns = [[row[i] if i < len(row) else None for row in table] for i in range(modal)]

    # A header row: the first line's cells aren't dates, while a column below it is.
    dates = [_date_format(values[1:]) for values in columns]
    draft.has_header = any(is_date and not _date_format(values[:1])[0] for (is_date, _), values in zip(dates, columns, strict=True))
    if not draft.has_header:
        dates = [_date_format(values) for values in columns]
    body = [values[1:] if draft.has_header else values for values in columns]
    header = [values[0] if draft.has_header else None for values in columns]

    date_column = next((i for i, (is_date, _) in enumerate(dates) if is_date), None)
    if date_column is None:
        return draft
    draft.date_column, draft.date_format = date_column, dates[date_column][1]

    numeric: list[int] = []
    text: list[int] = []
    marks: set[str] = set()
    for i, values in enumerate(body):
        if i == date_column or not _filled(values):
            continue
        is_number, mark = _decimal_mark(values)
        if is_number:
            numeric.append(i)
            if mark:
                marks.add(mark)
        else:
            text.append(i)
    if len(marks) == 1:
        draft.decimal_mark = marks.pop()

    currency = next((i for i in text if _is_currency(header[i], body[i])), None)
    accounts = [i for i in text if i != currency]
    if accounts and numeric:
        draft.shape = "rows"
        draft.account_column, draft.value_column, draft.currency_column = accounts[0], numeric[0], currency
    elif numeric and draft.has_header:
        draft.shape = "columns"
    return draft
