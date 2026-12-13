"""The values a spreadsheet gives, read with a user-chosen layout (schemas/valuation_import.py's
ValuationLayout), in either shape: one row per value, or one column per account.

Strict like the other imports: a cell that doesn't fit the layout rejects its value, with the
reason, rather than being guessed at; the rest still import. A real date or number cell (XLSX)
is taken as it is; one written as text goes through the same parse_date / parse_number as CSV.

A value is rounded half-even to 2 decimals, as valuations keep them. The same account and day
given twice rejects both: neither is guessed to be the right one. An account name the layout
doesn't map yet isn't rejected: it's listed in `unmapped`, and saving waits for the user to map
or skip it.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_EVEN, Decimal

from app.modules.wealth.schemas.valuation_import import MAX_LABEL, ValuationLayout
from app.modules.wealth.services.valuation_import.sheet import Sheet, cell_text
from app.platform.file_import.csv import DATE_RANGE_YEARS, parse_date, parse_number
from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.xlsx import MAX_ROWS, Cell

CENTS = Decimal("0.01")
MAX_VALUE = Decimal("1e12")


@dataclass(frozen=True)
class ReadValue:
    line: int  # 1-based, in the file
    label: str  # the account as the file names it
    account_id: int
    date: date
    value: Decimal  # rounded to 2 decimals
    file_value: Decimal


@dataclass(frozen=True)
class Rejected:
    line: int
    reason: str


@dataclass
class SheetValues:
    labels: list[str] = field(default_factory=list)
    unmapped: list[str] = field(default_factory=list)
    values: list[ReadValue] = field(default_factory=list)
    rejected: list[Rejected] = field(default_factory=list)
    skipped: int = 0  # values of accounts mapped to "skip"


# --- Cells -------------------------------------------------------------------------------------


class WrongCellError(ValueError):
    """A cell holds another kind of value than its column's: a number for a date, a date for a
    value. Its message is the reason shown with the rejected value."""


def _label(cell: Cell) -> str:
    return cell_text(cell).strip()[:MAX_LABEL]


def read_date(cell: Cell, layout: ValuationLayout, today: date | None = None) -> date:
    if cell is None:
        raise ValueError("empty date")
    if isinstance(cell, Decimal):
        raise WrongCellError(f"{cell_text(cell)} is a number, not a date")
    if isinstance(cell, date):
        today = today or datetime.now(UTC).date()
        if abs(cell.year - today.year) > DATE_RANGE_YEARS:
            raise ValueError(f"{cell.isoformat()} is too far from today")
        return cell
    if layout.date_format is None:
        raise ValueError(f"{cell!r} is written as text: choose the format its dates are written in")
    return parse_date(cell, layout.date_format, today)


def read_value(cell: Cell, layout: ValuationLayout) -> Decimal:
    if cell is None:
        raise ValueError("empty value")
    if isinstance(cell, date):
        raise WrongCellError(f"{cell.isoformat()} is a date, not a value")
    number = cell if isinstance(cell, Decimal) else parse_number(cell, layout.decimal_mark, "value")
    if abs(number) >= MAX_VALUE:
        raise ValueError(f"{cell_text(cell)} is out of range")
    return number


def _at(row: list[Cell], column: int | None) -> Cell:
    return row[column] if column is not None and column < len(row) else None


# --- Reading -----------------------------------------------------------------------------------


class _Reader:
    def __init__(self, layout: ValuationLayout, currencies: dict[int, str]) -> None:
        self.layout = layout
        self.currencies = currencies
        self.out = SheetValues()

    def label(self, label: str) -> int | None:
        """The account `label` maps to; None for a skipped or unmapped one."""
        if label not in self.out.labels:
            self.out.labels.append(label)
        if label not in self.layout.accounts:
            if label not in self.out.unmapped:
                self.out.unmapped.append(label)
            return None
        return self.layout.accounts[label]

    def add(self, line: int, label: str, account_id: int, day: date, cell: Cell, where: str) -> None:
        try:
            number = read_value(cell, self.layout)
        except ValueError as exc:
            self.out.rejected.append(Rejected(line, f"{where}: {exc}"))
            return
        rounded = number.quantize(CENTS, rounding=ROUND_HALF_EVEN)
        self.out.values.append(ReadValue(line, label, account_id, day, rounded, number))

    def rows_shape(self, data: list[tuple[int, list[Cell]]]) -> None:
        layout = self.layout
        for line, row in data:
            where = f"Line {line}"
            label = _label(_at(row, layout.account_column))
            if not label:
                self.out.rejected.append(Rejected(line, f"{where}: no account"))
                continue
            account_id = self.label(label)
            if label not in layout.accounts:
                continue
            if account_id is None:
                self.out.skipped += 1
                continue
            currency = _label(_at(row, layout.currency_column)).upper()
            expected = self.currencies.get(account_id)
            if currency and expected and currency != expected:
                self.out.rejected.append(
                    Rejected(line, f"{where}: the value is in {currency} but {label} is in {expected}")
                )
                continue
            try:
                day = read_date(_at(row, layout.date_column), layout)
            except ValueError as exc:
                self.out.rejected.append(Rejected(line, f"{where}: {exc}"))
                continue
            self.add(line, label, account_id, day, _at(row, layout.value_column), where)

    def columns_shape(self, header: list[Cell], data: list[tuple[int, list[Cell]]]) -> None:
        layout = self.layout
        columns: list[tuple[int, str]] = []
        for column, cell in enumerate(header):
            label = _label(cell)
            if column == layout.date_column or not label:
                continue
            if label in (name for _, name in columns):
                raise ImportFileError(f"Two columns are both named {label!r}: rename one of them.")
            columns.append((column, label))
        if not columns:
            raise ImportFileError("The header row names no account next to the date column.")
        mapped = [(column, label, self.label(label)) for column, label in columns]

        for line, row in data:
            cells = [(column, label, account_id, _at(row, column)) for column, label, account_id in mapped]
            wanted = [entry for entry in cells if entry[3] is not None and entry[1] in layout.accounts]
            self.out.skipped += sum(1 for entry in wanted if entry[2] is None)
            wanted = [entry for entry in wanted if entry[2] is not None]
            if not wanted:
                continue
            try:
                day = read_date(_at(row, layout.date_column), layout)
            except ValueError as exc:
                self.out.rejected.append(Rejected(line, f"Line {line}: {exc}"))
                continue
            for _, label, account_id, cell in wanted:
                self.add(line, label, account_id, day, cell, f"Line {line}, {label}")

    def reject_duplicates(self) -> None:
        by_day: dict[tuple[int, date], list[ReadValue]] = {}
        for value in self.out.values:
            by_day.setdefault((value.account_id, value.date), []).append(value)
        for (_, day), group in by_day.items():
            if len(group) < 2:
                continue
            lines = " and ".join(str(value.line) for value in group)
            reason = f"{group[0].label} on {day.isoformat()} is given more than once (lines {lines})"
            self.out.rejected.extend(Rejected(value.line, f"Line {value.line}: {reason}") for value in group)
        self.out.values = [value for value in self.out.values if len(by_day[(value.account_id, value.date)]) == 1]
        self.out.rejected.sort(key=lambda rejected: rejected.line)


def read_values(sheet: Sheet, layout: ValuationLayout, currencies: dict[int, str]) -> SheetValues:
    """Every value the sheet gives with this layout. `currencies` is each mapped account's
    currency, checked against the file's currency column. Raises ImportFileError when nothing at
    all can be read with these settings."""
    first_data = layout.skip_rows + (1 if layout.has_header else 0)
    data = [
        (line, row)
        for line, row in enumerate(sheet.rows[first_data:], start=first_data + 1)
        if any(cell is not None for cell in row)
    ]
    if not data:
        raise ImportFileError("The file has no data rows with these settings (check the lines to skip and the header).")
    if len(data) > MAX_ROWS:
        raise ImportFileError(f"The file has more than {MAX_ROWS:,} rows.")

    reader = _Reader(layout, currencies)
    if layout.shape == "rows":
        reader.rows_shape(data)
    else:
        header = sheet.rows[layout.skip_rows] if layout.skip_rows < len(sheet.rows) else []
        reader.columns_shape(header, data)
    reader.reject_duplicates()

    out = reader.out
    if not out.values and not out.skipped and not out.unmapped and out.rejected:
        first = out.rejected[0]
        raise ImportFileError(f"No value could be read with these settings. {first.reason}.")
    return out
