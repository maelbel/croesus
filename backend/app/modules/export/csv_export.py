"""Export everything: a ZIP of one CSV per table of the user's own rows, with a README.

Format: UTF-8 with a BOM (so Excel shows accents), comma-delimited, CRLF line ends (RFC 4180).
Numbers are plain (`-1234.50`), dates `YYYY-MM-DD`, timestamps ISO 8601 in UTC, booleans
`true` / `false`, empty for none. Every text cell goes through safe_csv_cell(), so a label can't
run as a formula when the file is opened in a spreadsheet.
"""

import csv
import enum
import io
import zipfile
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from tempfile import SpooledTemporaryFile
from typing import IO

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, Numeric, select
from sqlalchemy.orm import Session

from app.core.csv_safety import safe_csv_cell
from app.core.users import User
from app.modules.export.tables import LEFT_OUT, TABLES, Column, ExportedTable

_BOM = "﻿"
_IN_MEMORY_BYTES = 10 * 1024 * 1024
README = "README.md"


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):  # before int: a bool is an int
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, datetime):
        moment = value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value
        return moment.replace(microsecond=0).isoformat() + "Z"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, enum.Enum):
        value = value.value
    return safe_csv_cell(str(value))


def kind_of(column: Column) -> str:
    """The column's type, as the README names it."""
    if column.kind:
        return column.kind
    sql_type = column.source.type
    for sql, name in ((Boolean, "boolean"), (DateTime, "timestamp"), (Date, "date"), (Integer, "integer"),
                      (Numeric, "number"), (JSON, "text")):
        if isinstance(sql_type, sql):
            return name
    return "text"


def rows(db: Session, user: User, table: ExportedTable) -> Iterator[list[str]]:
    """The table's rows that are the user's own, as the cells written."""
    query = select(*(column.source.label(column.name) for column in table.columns)).select_from(table.model)
    for target, on in table.joins:
        query = query.outerjoin(target, on)
    query = query.where(table.model.user_id == user.id).order_by(*table.order_by)
    for row in db.execute(query):
        yield [
            _cell(column.transform(value) if column.transform else value)
            for column, value in zip(table.columns, row, strict=True)
        ]


def table_csv(db: Session, user: User, table: ExportedTable) -> bytes:
    out = io.StringIO()
    out.write(_BOM)
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(column.name for column in table.columns)
    writer.writerows(rows(db, user, table))
    return out.getvalue().encode("utf-8")


def readme(exported_on: date) -> str:
    lines = [
        "# Your Croesus data",
        "",
        (f"Exported on {exported_on.isoformat()}. One file per table, holding only your own data: your accounts and "
        "loans, shared with your household or not, and what's in them. Another member's items are never in it, even "
        "when they're shared with you."),
        "",
        "## Format",
        "",
        "- UTF-8 (with a byte order mark), comma-separated, one header row.",
        ("- Numbers: a dot as the decimal mark, no thousands separator, no currency sign, e.g. `-1234.50`. "
        "An amount is in its account's (or loan's) currency."),
        "- Dates: `YYYY-MM-DD`. Timestamps: ISO 8601 in UTC, e.g. `2026-12-13T09:30:00Z`.",
        "- Booleans: `true` or `false`. An empty cell means none.",
        ("- A text cell starting with `=`, `+`, `-`, `@`, a tab or a carriage return gets a leading `'`, so a "
        "spreadsheet shows it as text rather than running it as a formula."),
        "- `id` columns are each row's id; a column ending in `_id` points at a row of another file.",
        "- `valuations.csv` can be imported back with Import › Moving from a spreadsheet?",
        "",
        "## Files",
    ]
    for table in TABLES:
        lines += ["", f"### {table.file}", "", table.doc, "", "| Column | Type | Meaning |", "|---|---|---|"]
        lines += [f"| `{column.name}` | {kind_of(column)} | {column.doc} |" for column in table.columns]
    lines += ["", "## Not exported", ""]
    lines += [f"- `{name}`: {reason}" for name, reason in sorted(LEFT_OUT.items())]
    lines += ["- Your login and household invites: a password hash and invite token hashes.",
              "- Exchange rates and prices: caches shared by everyone on this Croesus.", ""]
    return "\n".join(lines)


def export_zip(db: Session, user: User, exported_on: date) -> IO[bytes]:
    """The ZIP, rewound, in memory up to 10 MB and in a temporary file past that."""
    buffer = SpooledTemporaryFile(max_size=_IN_MEMORY_BYTES)  # noqa: SIM115 - returned to be streamed
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(README, readme(exported_on))
        for table in TABLES:
            archive.writestr(table.file, table_csv(db, user, table))
    buffer.seek(0)
    return buffer
