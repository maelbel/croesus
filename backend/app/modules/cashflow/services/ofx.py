"""OFX / QFX bank statement parsing: the bank or card statement in a file read by
app/platform/file_import/ofx.py, as a `Statement`.

Everything here treats the file as untrusted input: a malformed file raises OfxError with a
message meant for the user, and a malformed transaction is reported as rejected rather than
guessed at. Bank text (labels) is returned as-is; escaping is the UI's job.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.platform.file_import.ofx import (
    OfxError,
    OfxNode,
    looks_like_ofx,
    parse_ofx_date,
    parse_ofx_number,
    read_ofx,
)
from app.platform.file_import.uploads import MAX_FILE_BYTES

__all__ = ["MAX_FILE_BYTES", "MAX_TRANSACTIONS", "OfxError", "looks_like_ofx", "parse_ofx"]

MAX_TRANSACTIONS = 20_000


@dataclass(frozen=True)
class ParsedTransaction:
    fitid: str | None
    date: date
    amount: Decimal
    label: str


@dataclass(frozen=True)
class RejectedRow:
    index: int  # position of the transaction in the file, from 1
    reason: str


@dataclass
class Statement:
    format: str  # "ofx1" or "ofx2"
    currency: str | None
    transactions: list[ParsedTransaction] = field(default_factory=list)
    rejected: list[RejectedRow] = field(default_factory=list)
    balance: Decimal | None = None
    balance_date: date | None = None


def parse_ofx(data: bytes) -> Statement:
    document = read_ofx(data)
    return _statement_from_tree(document.root, document.format)


# --- Statement extraction ----------------------------------------------------------------------


def _statement_from_tree(ofx: OfxNode, fmt: str) -> Statement:
    statements = [
        stmtrs
        for msgs in ("BANKMSGSRSV1", "CREDITCARDMSGSRSV1")
        for msg in ofx.find_all(msgs)
        for trnrs in msg.children
        for stmtrs in trnrs.children
        if stmtrs.name in ("STMTRS", "CCSTMTRS")
    ]
    if not statements:
        raise OfxError("The file has no bank or card statement.")
    if len(statements) > 1:
        raise OfxError(
            f"The file contains {len(statements)} accounts. Export one account per file and import them one at a time."
        )
    stmtrs = statements[0]

    banktranlist = stmtrs.find("BANKTRANLIST")
    rows = banktranlist.find_all("STMTTRN") if banktranlist is not None else []
    if len(rows) > MAX_TRANSACTIONS:
        raise OfxError(f"The file has more than {MAX_TRANSACTIONS:,} transactions. Export a shorter period.")

    statement = Statement(format=fmt, currency=(stmtrs.text("CURDEF") or None))
    for index, row in enumerate(rows, start=1):
        try:
            statement.transactions.append(_parse_transaction(row))
        except ValueError as exc:
            statement.rejected.append(RejectedRow(index=index, reason=str(exc)))

    ledgerbal = stmtrs.find("LEDGERBAL")
    if ledgerbal is not None:
        try:
            statement.balance = _parse_amount(ledgerbal.text("BALAMT"))
            statement.balance_date = parse_ofx_date(ledgerbal.text("DTASOF"))
        except ValueError:
            statement.balance = statement.balance_date = None  # an unusable balance is just absent
    return statement


def _parse_transaction(row: OfxNode) -> ParsedTransaction:
    name = (row.text("NAME") or "").strip()
    memo = (row.text("MEMO") or "").strip()
    label = name if not memo or memo in name else f"{name} {memo}".strip()
    if not label:
        raise ValueError("missing label")
    return ParsedTransaction(
        fitid=(row.text("FITID") or "").strip() or None,
        date=parse_ofx_date(row.text("DTPOSTED")),
        amount=_parse_amount(row.text("TRNAMT")),
        label=label,
    )


def _parse_amount(raw: str | None) -> Decimal:
    return parse_ofx_number(raw, "amount").quantize(Decimal("0.01"))
