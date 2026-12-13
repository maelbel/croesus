"""Reading an uploaded XLSX workbook into a grid of typed cells, one sheet at a time.

The workbook is untrusted input:
- it's a ZIP, so its declared uncompressed size is checked before anything is decompressed
  (against ZIP bombs), and so is its number of entries;
- openpyxl reads its XML through defusedxml (installed), so DTDs and entities are refused;
- it's opened with data_only=True: a formula is never evaluated, its cell reads as the value the
  spreadsheet last saved (empty if it never saved one). Macros, external links and embedded
  objects are never followed;
- sheets, rows and columns are capped. A workbook past a cap is refused, not truncated.

Cells come out typed: an Excel date as a `date`, a number as a `Decimal` from its stored value,
text as stripped `str`, an empty cell as None.
"""

import io
import zipfile
from datetime import date, datetime
from decimal import Decimal

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.uploads import MAX_FILE_BYTES

type Cell = str | date | Decimal | None

MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_ZIP_ENTRIES = 1000
MAX_SHEETS = 20
MAX_ROWS = 5000
MAX_COLUMNS = 200

_ZIP_MAGIC = b"PK\x03\x04"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # the old binary .xls format
_ODS_MIMETYPE = b"application/vnd.oasis.opendocument.spreadsheet"


class XlsxError(ImportFileError):
    """The workbook can't be imported. The message is shown to the user as-is."""


def is_xlsx(data: bytes) -> bool:
    """Whether the bytes are an XLSX workbook (a ZIP holding xl/workbook.xml)."""
    if not data.startswith(_ZIP_MAGIC):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return "xl/workbook.xml" in archive.namelist()
    except zipfile.BadZipFile:
        return False


def refuse_other_spreadsheets(data: bytes) -> None:
    """Refuse an old .xls or an OpenDocument spreadsheet with a hint, instead of reading its bytes
    as CSV."""
    if data.startswith(_OLE_MAGIC):
        raise XlsxError("This is an old Excel (.xls) file: save it as XLSX or CSV, then import it again.")
    if data.startswith(_ZIP_MAGIC) and _ODS_MIMETYPE in data[:200]:
        raise XlsxError("This is an OpenDocument (.ods) file: save it as XLSX or CSV, then import it again.")
    if data.startswith(_ZIP_MAGIC):
        raise XlsxError("This file is compressed but isn't an XLSX workbook.")


def _check_archive(data: bytes) -> None:
    if len(data) > MAX_FILE_BYTES:
        raise XlsxError(f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile:
        raise XlsxError("The workbook is damaged and can't be read.") from None
    if len(entries) > MAX_ZIP_ENTRIES:
        raise XlsxError("The workbook has too many parts to be read.")
    if sum(entry.file_size for entry in entries) > MAX_UNCOMPRESSED_BYTES:
        raise XlsxError(f"The workbook is larger than {MAX_UNCOMPRESSED_BYTES // (1024 * 1024)} MB once uncompressed.")


def _open(data: bytes):
    _check_archive(data)
    try:
        return load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    except (InvalidFileException, zipfile.BadZipFile, KeyError, OSError, ValueError) as exc:
        raise XlsxError(f"The workbook can't be read ({exc.__class__.__name__}).") from None


def _cell(value: object) -> Cell:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, bool):
        return str(value).upper()
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value))  # the shortest text that reads back as the stored double
    text = str(value).strip()
    return text or None


def sheet_names(data: bytes) -> list[str]:
    workbook = _open(data)
    try:
        names = workbook.sheetnames
    finally:
        workbook.close()
    if len(names) > MAX_SHEETS:
        raise XlsxError(f"The workbook has more than {MAX_SHEETS} sheets.")
    return names


def read_sheet(data: bytes, sheet: str | None = None) -> tuple[str, list[list[Cell]]]:
    """The sheet's rows as typed cells, trailing empty cells and rows dropped, with the sheet's
    name. Without `sheet`, the sheet with the most rows (the first of them on a tie): a tracker
    often has a short notes or readme sheet before its data."""
    workbook = _open(data)
    try:
        names = workbook.sheetnames
        if len(names) > MAX_SHEETS:
            raise XlsxError(f"The workbook has more than {MAX_SHEETS} sheets.")
        if sheet is not None:
            if sheet not in names:
                raise XlsxError(f"The workbook has no sheet named {sheet!r}.")
            return sheet, _read_rows(workbook[sheet])
        sheets = [(name, _read_rows(workbook[name])) for name in names]
        return max(sheets, key=lambda named: len(named[1]))
    finally:
        workbook.close()


def _read_rows(worksheet) -> list[list[Cell]]:
    rows: list[list[Cell]] = []
    for raw in worksheet.iter_rows(values_only=True):
        cells = [_cell(value) for value in raw]
        while cells and cells[-1] is None:
            cells.pop()
        if len(cells) > MAX_COLUMNS:
            raise XlsxError(f"The sheet has more than {MAX_COLUMNS} columns.")
        rows.append(cells)
        if len(rows) > MAX_ROWS + 50:  # a few lines of title above the data are allowed
            raise XlsxError(f"The sheet has more than {MAX_ROWS:,} rows.")
    while rows and not rows[-1]:
        rows.pop()
    return rows
