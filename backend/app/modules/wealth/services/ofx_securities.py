"""The securities an OFX investment file describes in <SECLIST>, and how a <SECID> in its
positions or operations names one: its ISIN (when the id is one), its ticker and its name."""

from dataclasses import dataclass

from app.modules.wealth.services.position_import.statement import is_valid_isin
from app.platform.file_import.ofx import OfxNode


@dataclass(frozen=True)
class Security:
    isin: str | None
    symbol: str | None
    name: str


def security_id(node: OfxNode) -> tuple[str, str] | None:
    """The (UNIQUEIDTYPE, UNIQUEID) of the node's <SECID>, or None without one."""
    secid = node.find("SECID")
    if secid is None:
        return None
    unique_id = (secid.text("UNIQUEID") or "").strip()
    return ((secid.text("UNIQUEIDTYPE") or "").strip().upper(), unique_id) if unique_id else None


def securities(root: OfxNode) -> dict[tuple[str, str], OfxNode]:
    """Each security's <SECINFO>, by its (UNIQUEIDTYPE, UNIQUEID)."""
    found = {}
    for msg in root.find_all("SECLISTMSGSRSV1"):
        for seclist in msg.find_all("SECLIST"):
            for info in seclist.children:  # STOCKINFO, MFINFO, DEBTINFO, OPTINFO, OTHERINFO
                secinfo = info.find("SECINFO")
                key = security_id(secinfo) if secinfo is not None else None
                if key is not None:
                    found[key] = secinfo
    return found


def describe(key: tuple[str, str], known: dict[tuple[str, str], OfxNode]) -> Security:
    """The security a <SECID> names. Raises ValueError for an id declared as an ISIN that isn't
    a valid one."""
    id_type, unique_id = key
    secinfo = known.get(key)
    name = (secinfo.text("SECNAME") if secinfo is not None else None) or ""
    ticker = ((secinfo.text("TICKER") if secinfo is not None else None) or "").strip().upper()
    if id_type == "ISIN" and not is_valid_isin(unique_id.upper()):
        raise ValueError(f"{unique_id!r} isn't a valid ISIN")
    isin = unique_id.upper() if id_type == "ISIN" or is_valid_isin(unique_id.upper()) else None
    symbol = ticker if ticker and ticker != isin else (unique_id if id_type == "TICKER" else None)
    return Security(isin=isin, symbol=symbol, name=name or unique_id)
