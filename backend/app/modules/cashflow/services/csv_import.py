"""Reading bank CSV exports with a user-chosen layout (see schemas/csv.py's CsvLayout).

The output is the same Statement the OFX parser returns, so duplicate detection, the preview,
reconciliation and undo work unchanged.

Strict by design: a value that doesn't fit the chosen layout is rejected with a reason rather than
guessed at. In particular a decimal mark can't be mistaken for a thousands separator: thousands
groups must have exactly 3 digits, so "12,50" read with a "." decimal mark is refused instead of
becoming 1250, and a value that would also read as thousands with the other mark ("1.234" with
".") is refused as ambiguous. Any other number of decimals is accepted ("10.000000", as some
brokers write amounts) and rounded to the cent, half up.
"""

import csv
import io
import re
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.modules.cashflow.schemas.csv import CsvLayout, CsvLayoutDraft, DateFormat
from app.modules.cashflow.services.errors import ImportFileError
from app.modules.cashflow.services.ofx import (
    MAX_FILE_BYTES,
    MAX_TRANSACTIONS,
    ParsedTransaction,
    RejectedRow,
    Statement,
)

INSPECT_ROWS = 20
MAX_CELL_PREVIEW = 200
DATE_RANGE_YEARS = 20

DATE_FORMATS: dict[str, str] = {
    "dd/mm/yyyy": "%d/%m/%Y",
    "dd-mm-yyyy": "%d-%m-%Y",
    "dd.mm.yyyy": "%d.%m.%Y",
    "dd/mm/yy": "%d/%m/%y",
    "yyyy-mm-dd": "%Y-%m-%d",
    "mm/dd/yyyy": "%m/%d/%Y",
}

_SPACES = "   "
_CURRENCY = re.compile(r"^(?:[€$£]|EUR|USD|GBP|CHF)\s*|\s*(?:[€$£]|EUR|USD|GBP|CHF)$", re.IGNORECASE)


class CsvError(ImportFileError):
    """The CSV file can't be imported with these settings. The message is shown to the user."""


# --- Decoding and splitting --------------------------------------------------------------------


def decode_csv(data: bytes) -> str:
    if len(data) > MAX_FILE_BYTES:
        raise CsvError(f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    if not data.strip():
        raise CsvError("The file is empty.")
    if b"\x00" in data:
        raise CsvError("This doesn't look like a CSV file.")
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="strict")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def split_rows(text: str, delimiter: str) -> list[list[str]]:
    try:
        return list(csv.reader(io.StringIO(text), delimiter=delimiter, strict=True))
    except csv.Error as exc:
        raise CsvError(f"The file isn't valid CSV ({exc}).") from None


# --- Values ------------------------------------------------------------------------------------


def parse_amount(raw: str, decimal_mark: str) -> Decimal:
    value = raw.strip()
    if not value:
        raise ValueError("empty amount")
    value = _CURRENCY.sub("", value).strip()
    negative = False
    if value.startswith("(") and value.endswith(")"):
        negative, value = True, value[1:-1].strip()
    if value.endswith("-"):
        negative, value = True, value[:-1].strip()
    if value[:1] in "+-":
        negative, value = negative or value[0] == "-", value[1:].strip()

    thousands = "." if decimal_mark == "," else ","
    mark = re.escape(decimal_mark)
    for separator in (thousands, *_SPACES):
        sep = re.escape(separator)
        if re.fullmatch(rf"\d{{1,3}}(?:{sep}\d{{3}})+(?:{mark}\d+)?", value):
            value = value.replace(separator, "")
            break
    if not re.fullmatch(rf"\d+(?:{mark}\d+)?", value):
        raise ValueError(f"{raw.strip()!r} isn't an amount with {decimal_mark!r} as decimal mark")
    # "1.234" read with "." could be 1,234 written with "." as the thousands separator: refused
    # rather than guessed. Neither "10.000000" nor "0.125" can be thousands, so they're read.
    if re.fullmatch(rf"[1-9]\d{{0,2}}(?:{mark}\d{{3}})+", value):
        raise ValueError(f"{raw.strip()!r} is ambiguous with {decimal_mark!r} as decimal mark (it could be thousands)")
    try:
        amount = Decimal(value.replace(decimal_mark, "."))
    except InvalidOperation:
        raise ValueError(f"{raw.strip()!r} isn't an amount") from None
    if amount >= Decimal("1e12"):
        raise ValueError(f"{raw.strip()!r} is out of range")
    return (-amount if negative else amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def parse_date(raw: str, date_format: DateFormat, today: date | None = None) -> date:
    value = raw.strip().split(" ")[0].split("T")[0]
    try:
        parsed = datetime.strptime(value, DATE_FORMATS[date_format]).replace(tzinfo=UTC).date()
    except ValueError:
        raise ValueError(f"{raw.strip()!r} isn't a date in {date_format}") from None
    today = today or datetime.now(UTC).date()
    if abs(parsed.year - today.year) > DATE_RANGE_YEARS:
        raise ValueError(f"{raw.strip()!r} is too far from today, check the date format")
    return parsed


# --- Reading a statement -----------------------------------------------------------------------


def _cell(row: list[str], index: int | None) -> str:
    return row[index].strip() if index is not None and index < len(row) else ""


def _row_amount(row: list[str], layout: CsvLayout) -> Decimal:
    if layout.amount_column is not None:
        return parse_amount(_cell(row, layout.amount_column), layout.decimal_mark)
    debit_raw, credit_raw = _cell(row, layout.debit_column), _cell(row, layout.credit_column)
    debit = parse_amount(debit_raw, layout.decimal_mark) if debit_raw else None
    credit = parse_amount(credit_raw, layout.decimal_mark) if credit_raw else None
    if debit is not None and credit is not None and debit and credit:
        raise ValueError("both a debit and a credit")
    if debit:
        return -abs(debit)
    if credit:
        return abs(credit)
    if debit is not None or credit is not None:
        return Decimal("0.00")
    raise ValueError("no debit or credit")


def read_csv(data: bytes, layout: CsvLayout, today: date | None = None) -> Statement:
    rows = split_rows(decode_csv(data), layout.delimiter)
    first_data_line = layout.skip_rows + (1 if layout.has_header else 0)
    numbered = [
        (line, row)
        for line, row in enumerate(rows[first_data_line:], start=first_data_line + 1)
        if any(cell.strip() for cell in row)
    ]
    if not numbered:
        raise CsvError("The file has no data rows with these settings (check the lines to skip and the header).")
    if len(numbered) > MAX_TRANSACTIONS:
        raise CsvError(f"The file has more than {MAX_TRANSACTIONS:,} rows. Export a shorter period.")

    statement = Statement(format="csv", currency=None)
    balances: list[tuple[int, date, Decimal]] = []
    needed = layout.columns_needed()
    for position, (line, row) in enumerate(numbered):
        try:
            if len(row) < needed:
                raise ValueError(f"only {len(row)} columns, the layout needs {needed}")
            day = parse_date(_cell(row, layout.date_column), layout.date_format, today)
            label = " ".join(_cell(row, c) for c in layout.label_columns if _cell(row, c))
            if not label:
                raise ValueError("missing label")
            statement.transactions.append(
                ParsedTransaction(fitid=None, date=day, amount=_row_amount(row, layout), label=label)
            )
        except ValueError as exc:
            statement.rejected.append(RejectedRow(index=line, reason=str(exc)))
            continue
        if layout.balance_column is not None and _cell(row, layout.balance_column):
            try:
                balances.append((position, day, parse_amount(_cell(row, layout.balance_column), layout.decimal_mark)))
            except ValueError:
                pass  # an unreadable balance just isn't used for reconciliation

    if not statement.transactions:
        first = statement.rejected[0]
        raise CsvError(f"No row could be read with these settings. Line {first.index}: {first.reason}.")

    statement.balance, statement.balance_date = _closing_balance(balances)
    return statement


def _closing_balance(balances: list[tuple[int, date, Decimal]]) -> tuple[Decimal | None, date | None]:
    """The balance after the most recent day. Rows of that day are in file order, so the
    end-of-day balance is the last of them in an oldest-first file and the first of them in a
    newest-first one."""
    if not balances:
        return None, None
    latest = max(day for _, day, _ in balances)
    same_day = [entry for entry in balances if entry[1] == latest]
    newest_first = balances[0][1] > balances[-1][1]
    _, day, value = same_day[0] if newest_first else same_day[-1]
    return value, day


# --- Inspecting a file and guessing its layout -------------------------------------------------

_HEADER_HINTS = {
    "date": ("date", "date opération", "date operation", "date valeur", "booking date", "transaction date"),
    "label": ("libellé", "libelle", "label", "description", "opération", "operation", "détail", "detail", "memo", "intitulé"),
    "debit": ("débit", "debit", "withdrawal", "sortie"),
    "credit": ("crédit", "credit", "deposit", "entrée", "entree"),
    "amount": ("montant", "amount", "somme", "value"),
    "balance": ("solde", "balance"),
}


def _guess_delimiter(text: str) -> str:
    lines = [line for line in text.splitlines()[:INSPECT_ROWS * 2] if line.strip()]
    best, best_score = ";", -1
    for delimiter in (";", "\t", ",", "|"):
        counts = [len(row) for row in csv.reader(lines, delimiter=delimiter)]
        if not counts:
            continue
        modal = max(set(counts), key=counts.count)
        score = counts.count(modal) * (modal - 1)
        if modal > 1 and score > best_score:
            best, best_score = delimiter, score
    return best


def _role_from_header(cell: str) -> str | None:
    text = cell.strip().casefold()
    for role, hints in _HEADER_HINTS.items():
        if any(text == hint or text.startswith(hint) for hint in hints):
            return role
    return None


def _parses(values: list[str], parse) -> bool:
    filled = [v for v in values if v.strip()]
    if not filled:
        return False
    try:
        for value in filled:
            parse(value)
    except ValueError:
        return False
    return True


def detect_layout(text: str, today: date | None = None) -> CsvLayoutDraft:
    """Best-effort guess at a layout. Anything uncertain is left empty for the user to choose."""
    delimiter = _guess_delimiter(text)
    rows = [row for row in split_rows(text, delimiter)[: INSPECT_ROWS * 2]]
    widths = [len(row) for row in rows if any(c.strip() for c in row)]
    if not widths:
        return CsvLayoutDraft(delimiter=delimiter)
    modal = max(set(widths), key=widths.count)
    skip_rows = next(i for i, row in enumerate(rows) if len(row) == modal)
    table = rows[skip_rows:]
    header_roles = [_role_from_header(cell) for cell in table[0]]
    has_header = any(header_roles) or not any(_looks_numeric_or_date(cell) for cell in table[0])
    sample = table[1:] if has_header else table
    columns = [[row[i] if i < len(row) else "" for row in sample] for i in range(modal)]

    draft = CsvLayoutDraft(delimiter=delimiter, skip_rows=skip_rows, has_header=has_header)
    for date_format in ("dd/mm/yyyy", "yyyy-mm-dd", "dd-mm-yyyy", "dd.mm.yyyy", "dd/mm/yy", "mm/dd/yyyy"):
        for index, values in enumerate(columns):
            if _parses(values, lambda v, f=date_format: parse_date(v, f, today)):
                draft.date_format, draft.date_column = date_format, index
                break
        if draft.date_column is not None:
            break

    numeric = [i for i, values in enumerate(columns) if i != draft.date_column and _is_amount_column(values)]
    draft.decimal_mark = _guess_decimal_mark([columns[i] for i in numeric])
    roles = {role: i for i, role in enumerate(header_roles) if role} if has_header else {}
    if "debit" in roles and "credit" in roles:
        draft.debit_column, draft.credit_column = roles["debit"], roles["credit"]
    elif "amount" in roles:
        draft.amount_column = roles["amount"]
    elif numeric:
        draft.amount_column = numeric[0]
    if "balance" in roles and roles["balance"] not in (draft.amount_column, draft.debit_column, draft.credit_column):
        draft.balance_column = roles["balance"]

    taken = {draft.date_column, draft.amount_column, draft.debit_column, draft.credit_column, draft.balance_column}
    if "label" in roles and roles["label"] not in taken:
        draft.label_columns = [roles["label"]]
    else:
        text_columns = [i for i, values in enumerate(columns) if i not in taken and i not in numeric and any(v.strip() for v in values)]
        draft.label_columns = text_columns[:1]
    return draft


def _looks_numeric_or_date(cell: str) -> bool:
    return bool(re.search(r"\d", cell)) and not re.search(r"[A-Za-zÀ-ÿ]{3,}", cell)


def _is_amount_column(values: list[str]) -> bool:
    filled = [v for v in values if v.strip()]
    return bool(filled) and all(re.fullmatch(r"[\s+\-(]*[\d\s  .,]+[)\-]?\s*(?:€|EUR)?", v.strip()) for v in filled)


def _guess_decimal_mark(columns: list[list[str]]) -> str | None:
    for mark in (",", "."):
        if columns and all(_parses(values, lambda v, m=mark: parse_amount(v, m)) for values in columns):
            return mark
    return None


def inspect_rows(text: str, delimiter: str) -> list[list[str]]:
    rows = split_rows(text, delimiter)[:INSPECT_ROWS]
    return [[cell[:MAX_CELL_PREVIEW] for cell in row] for row in rows]
