"""CSV primitives shared by the imports that read CSV exports with a user-chosen layout:
decoding, splitting into rows, and reading numbers.

Strict by design: a value that doesn't fit the chosen decimal mark is rejected with a reason rather
than guessed at. In particular a decimal mark can't be mistaken for a thousands separator:
thousands groups must have exactly 3 digits, so "12,50" read with a "." decimal mark is refused
instead of becoming 1250, and a value that would also read as thousands with the other mark
("1.234" with ".") is refused as ambiguous. Any other number of decimals is accepted.
"""

import csv
import io
import re
from decimal import Decimal, InvalidOperation
from typing import Literal

from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.uploads import MAX_FILE_BYTES

INSPECT_ROWS = 20
MAX_CELL_PREVIEW = 200

Delimiter = Literal[";", ",", "\t", "|"]
DecimalMark = Literal[",", "."]

_SPACES = "   "  # space, no-break space, narrow no-break space: thousands separators
_CURRENCY = re.compile(r"^(?:[€$£]|EUR|USD|GBP|CHF)\s*|\s*(?:[€$£]|EUR|USD|GBP|CHF)$", re.IGNORECASE)


class CsvError(ImportFileError):
    """The CSV file can't be imported with these settings. The message is shown to the user."""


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


def parse_number(raw: str, decimal_mark: str, what: str = "amount") -> Decimal:
    """A number as written, signs, currency marks and thousands separators allowed, not rounded.
    `what` names the value in errors ("'abc' isn't an amount ...")."""
    value = raw.strip()
    if not value:
        raise ValueError(f"empty {what}")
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
    article = "an" if what[:1] in "aeiou" else "a"
    if not re.fullmatch(rf"\d+(?:{mark}\d+)?", value):
        raise ValueError(f"{raw.strip()!r} isn't {article} {what} with {decimal_mark!r} as decimal mark")
    # "1.234" read with "." could be 1,234 written with "." as the thousands separator: refused
    # rather than guessed. Neither "10.000000" nor "0.125" can be thousands, so they're read.
    if re.fullmatch(rf"[1-9]\d{{0,2}}(?:{mark}\d{{3}})+", value):
        raise ValueError(f"{raw.strip()!r} is ambiguous with {decimal_mark!r} as decimal mark (it could be thousands)")
    try:
        number = Decimal(value.replace(decimal_mark, "."))
    except InvalidOperation:
        raise ValueError(f"{raw.strip()!r} isn't {article} {what}") from None
    if number >= Decimal("1e12"):
        raise ValueError(f"{raw.strip()!r} is out of range")
    return -number if negative else number


def guess_delimiter(text: str) -> str:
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


def inspect_rows(text: str, delimiter: str) -> list[list[str]]:
    rows = split_rows(text, delimiter)[:INSPECT_ROWS]
    return [[cell[:MAX_CELL_PREVIEW] for cell in row] for row in rows]
