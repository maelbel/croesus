"""Operations from an OFX / QFX investment statement's <INVTRANLIST> (issue #188's table):

- BUY* / SELL*: a buy / a sale; fees = COMMISSION + FEES + TAXES; amount = TOTAL
- INCOME: a dividend (DIV, CGLONG, CGSHORT, MISC) or interest (INTEREST)
- REINVEST: a dividend plus a buy of what it paid for
- INVEXPENSE, MARGININTEREST: a fee
- SPLIT: a split, ratio NUMERATOR / DENOMINATOR
- INVBANKTRAN: a deposit (money in) or a withdrawal (money out)
- TRANSFER, RETOFCAP, JRNLFUND, JRNLSEC, CLOSUREOPT: rejected, not supported

Securities are named through <SECLIST> (ofx_securities.py).
"""

from decimal import Decimal

from app.modules.wealth.models.operation import OperationType
from app.modules.wealth.services.ofx_securities import (
    Security,
    describe,
    securities,
    security_id,
)
from app.modules.wealth.services.operation_import.statement import (
    MAX_OPERATIONS,
    OperationStatement,
    ParsedOperation,
    RejectedOperation,
    make_operation,
)
from app.platform.file_import.ofx import (
    OfxError,
    OfxNode,
    parse_ofx_date,
    parse_ofx_number,
    read_ofx,
)

_UNSUPPORTED = {
    "TRANSFER": "securities transfers aren't supported",
    "RETOFCAP": "returns of capital aren't supported",
    "JRNLFUND": "journal entries aren't supported",
    "JRNLSEC": "journal entries aren't supported",
    "CLOSUREOPT": "option closures aren't supported",
}
_INCOME_TYPES = {"DIV": OperationType.DIVIDEND, "CGLONG": OperationType.DIVIDEND, "CGSHORT": OperationType.DIVIDEND,
                 "MISC": OperationType.DIVIDEND, "INTEREST": OperationType.INTEREST}


def parse_operations_ofx(data: bytes) -> OperationStatement:
    document = read_ofx(data)
    root = document.root
    statements = [
        stmtrs
        for msg in root.find_all("INVSTMTMSGSRSV1")
        for trnrs in msg.children
        for stmtrs in trnrs.children
        if stmtrs.name == "INVSTMTRS"
    ]
    if not statements:
        if root.find("BANKMSGSRSV1") or root.find("CREDITCARDMSGSRSV1"):
            raise OfxError("This is a bank statement, not investment operations: import it on a cash account.")
        raise OfxError("The file has no investment statement.")
    if len(statements) > 1:
        raise OfxError(
            f"The file contains {len(statements)} accounts. Export one account per file and import them one at a time."
        )
    invstmtrs = statements[0]
    tranlist = invstmtrs.find("INVTRANLIST")
    rows = [row for row in tranlist.children if row.name not in ("DTSTART", "DTEND")] if tranlist is not None else []
    if not rows:
        raise OfxError("The file's investment statement lists no operations.")
    if len(rows) > MAX_OPERATIONS:
        raise OfxError(f"The file has more than {MAX_OPERATIONS:,} operations. Export a shorter period.")

    known = securities(root)
    statement = OperationStatement(format=document.format, currency=invstmtrs.text("CURDEF") or None)
    for index, row in enumerate(rows, start=1):
        try:
            statement.operations.extend(_operations(row, known))
        except ValueError as exc:
            statement.rejected.append(RejectedOperation(index=index, reason=str(exc)))
    return statement


def _number(node: OfxNode, tag: str, what: str) -> Decimal | None:
    raw = node.text(tag)
    return parse_ofx_number(raw, what) if raw else None


def _security(node: OfxNode, known: dict) -> Security:
    key = security_id(node)
    if key is None:
        raise ValueError("missing security identifier")
    return describe(key, known)


def _invtran(node: OfxNode) -> tuple:
    """The record's (date, FITID, memo), from its <INVTRAN>."""
    invtran = node.find("INVTRAN")
    if invtran is None:
        raise ValueError("missing INVTRAN")
    day = parse_ofx_date(invtran.text("DTTRADE") or invtran.text("DTSETTLE"))
    return day, (invtran.text("FITID") or "").strip() or None, (invtran.text("MEMO") or "").strip() or None


def _fees(node: OfxNode) -> Decimal:
    return sum((_number(node, tag, "fees") or Decimal(0) for tag in ("COMMISSION", "FEES", "TAXES")), Decimal(0))


def _trade(row: OfxNode, known: dict, type_: OperationType) -> list[ParsedOperation]:
    detail = row.find("INVBUY" if type_ == OperationType.BUY else "INVSELL")
    if detail is None:
        raise ValueError(f"missing {'INVBUY' if type_ == OperationType.BUY else 'INVSELL'}")
    day, fitid, memo = _invtran(detail)
    security = _security(detail, known)
    total = _number(detail, "TOTAL", "amount")
    if total is None:
        raise ValueError("missing TOTAL")
    return [make_operation(
        day=day, type_=type_, amount=total, isin=security.isin, symbol=security.symbol, name=security.name,
        quantity=_number(detail, "UNITS", "quantity"), price=_number(detail, "UNITPRICE", "price"),
        fees=_fees(detail), label=memo, fitid=fitid,
    )]


def _operations(row: OfxNode, known: dict) -> list[ParsedOperation]:
    kind = row.name
    if kind in _UNSUPPORTED:
        raise ValueError(_UNSUPPORTED[kind])
    if kind.startswith("BUY"):
        return _trade(row, known, OperationType.BUY)
    if kind.startswith("SELL"):
        return _trade(row, known, OperationType.SELL)
    if kind == "INVBANKTRAN":
        return [_bank(row)]

    day, fitid, memo = _invtran(row)
    if kind == "INCOME":
        income = _INCOME_TYPES.get((row.text("INCOMETYPE") or "").strip().upper())
        if income is None:
            raise ValueError(f"unknown income type {row.text('INCOMETYPE')!r}")
        security = _security(row, known)
        return [make_operation(
            day=day, type_=income, amount=_required(row, "TOTAL"), isin=security.isin, symbol=security.symbol,
            name=security.name, label=memo, fitid=fitid,
        )]
    if kind == "REINVEST":
        security = _security(row, known)
        total = _required(row, "TOTAL")
        income = _INCOME_TYPES.get((row.text("INCOMETYPE") or "DIV").strip().upper(), OperationType.DIVIDEND)
        ids = {"isin": security.isin, "symbol": security.symbol, "name": security.name, "label": memo}
        return [
            make_operation(day=day, type_=income, amount=total, fitid=f"{fitid}:income" if fitid else None, **ids),
            make_operation(
                day=day, type_=OperationType.BUY, amount=total, quantity=_number(row, "UNITS", "quantity"),
                price=_number(row, "UNITPRICE", "price"), fees=_fees(row),
                fitid=f"{fitid}:buy" if fitid else None, **ids,
            ),
        ]
    if kind in ("INVEXPENSE", "MARGININTEREST"):
        security = _security(row, known) if kind == "INVEXPENSE" and row.find("SECID") is not None else None
        return [make_operation(
            day=day, type_=OperationType.FEE, amount=_required(row, "TOTAL"),
            isin=security.isin if security else None, symbol=security.symbol if security else None,
            name=security.name if security else None, label=memo, fitid=fitid,
        )]
    if kind == "SPLIT":
        security = _security(row, known)
        numerator, denominator = _required(row, "NUMERATOR"), _required(row, "DENOMINATOR")
        if denominator == 0:
            raise ValueError("a split's DENOMINATOR is 0")
        return [make_operation(
            day=day, type_=OperationType.SPLIT, amount=Decimal(0), isin=security.isin, symbol=security.symbol,
            name=security.name, split_ratio=numerator / denominator, label=memo, fitid=fitid,
        )]
    raise ValueError(f"<{kind}> operations aren't supported")


def _required(node: OfxNode, tag: str) -> Decimal:
    value = _number(node, tag, tag.lower())
    if value is None:
        raise ValueError(f"missing {tag}")
    return value


def _bank(row: OfxNode) -> ParsedOperation:
    stmttrn = row.find("STMTTRN")
    if stmttrn is None:
        raise ValueError("missing STMTTRN")
    amount = parse_ofx_number(stmttrn.text("TRNAMT"), "amount")
    if amount == 0:
        raise ValueError("a cash movement of 0")
    name = (stmttrn.text("NAME") or "").strip()
    memo = (stmttrn.text("MEMO") or "").strip()
    return make_operation(
        day=parse_ofx_date(stmttrn.text("DTPOSTED")),
        type_=OperationType.DEPOSIT if amount > 0 else OperationType.WITHDRAWAL,
        amount=amount,
        label=name if not memo or memo in name else f"{name} {memo}".strip(),
        fitid=(stmttrn.text("FITID") or "").strip() or None,
    )
