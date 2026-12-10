"""Positions from an OFX / QFX investment statement: its <INVPOSLIST>, each position joined to
the security described in <SECLIST> (name, ticker) through its <SECID>.

OFX positions carry no unit cost, so a position read here has none: an existing holding keeps
its own, and a new one starts at the file's price (see importer.py).
"""

from app.modules.wealth.models.asset import AssetClass
from app.modules.wealth.services.position_import.statement import (
    MAX_POSITIONS,
    ParsedPosition,
    PositionStatement,
    RejectedPosition,
    is_valid_isin,
    make_position,
)
from app.platform.file_import.ofx import OfxError, OfxNode, parse_ofx_number, read_ofx

_POSITION_CLASSES = {"POSSTOCK": AssetClass.STOCK, "POSMF": AssetClass.FUND}


def parse_positions_ofx(data: bytes) -> PositionStatement:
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
            raise OfxError("This is a bank statement, not investment positions: import it on a cash account.")
        raise OfxError("The file has no investment statement.")
    if len(statements) > 1:
        raise OfxError(
            f"The file contains {len(statements)} accounts. Export one account per file and import them one at a time."
        )
    invstmtrs = statements[0]
    poslist = invstmtrs.find("INVPOSLIST")
    rows = poslist.children if poslist is not None else []
    if not rows:
        raise OfxError("The file's investment statement lists no positions.")
    if len(rows) > MAX_POSITIONS:
        raise OfxError(f"The file has more than {MAX_POSITIONS:,} positions.")

    securities = _securities(root)
    statement = PositionStatement(format=document.format, currency=invstmtrs.text("CURDEF") or None)
    for index, row in enumerate(rows, start=1):
        try:
            position = _position(row, securities)
        except ValueError as exc:
            statement.rejected.append(RejectedPosition(index=index, reason=str(exc)))
            continue
        if position is not None:
            statement.positions.append(position)
    return statement


def _security_id(node: OfxNode) -> tuple[str, str] | None:
    secid = node.find("SECID")
    if secid is None:
        return None
    unique_id = (secid.text("UNIQUEID") or "").strip()
    return ((secid.text("UNIQUEIDTYPE") or "").strip().upper(), unique_id) if unique_id else None


def _securities(root: OfxNode) -> dict[tuple[str, str], OfxNode]:
    """Each security's <SECINFO>, by its (UNIQUEIDTYPE, UNIQUEID)."""
    found = {}
    for msg in root.find_all("SECLISTMSGSRSV1"):
        for seclist in msg.find_all("SECLIST"):
            for info in seclist.children:  # STOCKINFO, MFINFO, DEBTINFO, OPTINFO, OTHERINFO
                secinfo = info.find("SECINFO")
                key = _security_id(secinfo) if secinfo is not None else None
                if key is not None:
                    found[key] = secinfo
    return found


def _position(row: OfxNode, securities: dict[tuple[str, str], OfxNode]) -> ParsedPosition | None:
    invpos = row.find("INVPOS")
    key = _security_id(invpos) if invpos is not None else None
    if invpos is None or key is None:
        raise ValueError("missing security identifier")
    id_type, unique_id = key
    if (invpos.text("POSTYPE") or "LONG").strip().upper() == "SHORT":
        raise ValueError("short positions aren't supported")

    secinfo = securities.get(key)
    name = (secinfo.text("SECNAME") if secinfo is not None else None) or ""
    ticker = ((secinfo.text("TICKER") if secinfo is not None else None) or "").strip().upper()
    isin = unique_id.upper() if id_type == "ISIN" or is_valid_isin(unique_id.upper()) else None
    if id_type == "ISIN" and not is_valid_isin(unique_id.upper()):
        raise ValueError(f"{unique_id!r} isn't a valid ISIN")
    symbol = ticker if ticker and ticker != isin else (unique_id if id_type == "TICKER" else None)

    raw_price = invpos.text("UNITPRICE")
    return make_position(
        name=name or unique_id,
        isin=isin,
        symbol=symbol,
        quantity=parse_ofx_number(invpos.text("UNITS"), "quantity"),
        unit_cost=None,
        price=parse_ofx_number(raw_price, "price") if raw_price else None,
        asset_class=_POSITION_CLASSES.get(row.name, AssetClass.OTHER),
    )
