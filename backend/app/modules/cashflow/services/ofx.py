"""OFX / QFX bank statement parsing.

Two formats, one result (`Statement`):
- OFX 1.x is SGML: a `KEY:VALUE` header, then tags where leaf elements usually have no closing
  tag (`<TRNAMT>-12.50`). Parsed with the strict tokenizer below — no general SGML/HTML parser,
  no entity expansion beyond the five predefined ones, no declarations.
- OFX 2.x is XML. Parsed with defusedxml, which refuses DTDs and entity declarations, so
  billion-laughs and external-entity files fail instead of expanding.
QFX is OFX with a few Intuit-specific tags, which are ignored.

Everything here treats the file as untrusted input: a malformed file raises OfxError with a
message meant for the user, and a malformed transaction is reported as rejected rather than
guessed at. Bank text (labels) is returned as-is; escaping is the UI's job.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import Element

import defusedxml.ElementTree as SafeET
from defusedxml import DefusedXmlException

from app.modules.cashflow.services.errors import ImportFileError

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TRANSACTIONS = 20_000


class OfxError(ImportFileError):
    """The OFX/QFX file can't be imported. The message is shown to the user as-is."""


def looks_like_ofx(data: bytes) -> bool:
    """Whether the bytes are meant to be OFX/QFX (an XML declaration or an OFX 1.x header)."""
    head = data[:1024].lstrip(b"\xef\xbb\xbf")
    return bool(_XML_DECL.match(head)) or b"OFXHEADER:" in head.upper()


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


# --- Decoding and format detection -------------------------------------------------------------

_XML_DECL = re.compile(rb"^\s*<\?xml[^>]*\?>", re.IGNORECASE)
_XML_ENCODING = re.compile(rb"encoding\s*=\s*[\"']([A-Za-z0-9._-]+)[\"']", re.IGNORECASE)


def parse_ofx(data: bytes) -> Statement:
    if len(data) > MAX_FILE_BYTES:
        raise OfxError(f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    if not data.strip():
        raise OfxError("The file is empty.")
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]

    if _XML_DECL.match(data):
        return _parse_ofx2(data)
    if b"OFXHEADER:" in data[:1024].upper():
        return _parse_ofx1(data)
    raise OfxError("This doesn't look like an OFX or QFX file.")


def _decode(data: bytes, declared: str | None) -> str:
    candidates = []
    if declared:
        candidates.append({"1252": "cp1252", "UTF-8": "utf-8", "ISO-8859-1": "iso-8859-1"}.get(declared.upper(), declared))
    candidates += ["utf-8", "cp1252"]
    for encoding in candidates:
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    raise OfxError("The file's text encoding isn't supported.")


# --- OFX 1.x (SGML) ----------------------------------------------------------------------------

_SGML_TOKEN = re.compile(r"<(/?)([A-Za-z0-9.]+)>")
_SGML_ENTITIES = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&apos;": "'"}
_SGML_ENTITY = re.compile(r"&[A-Za-z]+;|&#\d+;")


@dataclass
class _Node:
    name: str
    value: str | None = None
    children: list["_Node"] = field(default_factory=list)

    def find(self, name: str) -> "_Node | None":
        for child in self.children:
            if child.name == name:
                return child
        return None

    def find_all(self, name: str) -> list["_Node"]:
        return [child for child in self.children if child.name == name]

    def text(self, name: str) -> str | None:
        node = self.find(name)
        return node.value if node is not None else None


def _unescape_sgml(text: str) -> str:
    def replace(match: re.Match) -> str:
        entity = match.group(0)
        if entity in _SGML_ENTITIES:
            return _SGML_ENTITIES[entity]
        if entity.startswith("&#"):
            return chr(int(entity[2:-1]))
        raise OfxError("The file uses an unsupported entity.")

    return _SGML_ENTITY.sub(replace, text)


def _parse_ofx1(data: bytes) -> Statement:
    head, sep, body = data.partition(b"<")
    if not sep:
        raise OfxError("The OFX file has a header but no content.")
    header: dict[str, str] = {}
    for line in head.decode("ascii", errors="replace").splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            header[key.strip().upper()] = value.strip()
    if header.get("DATA", "OFXSGML").upper() != "OFXSGML":
        raise OfxError("The OFX header declares an unsupported data format.")

    text = _decode(b"<" + body, header.get("CHARSET"))
    if "<!" in text or "<?" in text:
        raise OfxError("The OFX file contains declarations, which aren't allowed.")
    return _statement_from_tree(_build_sgml_tree(text), "ofx1")


def _build_sgml_tree(text: str) -> _Node:
    root = _Node("#root")
    stack = [root]
    tokens = list(_SGML_TOKEN.finditer(text))
    if not tokens:
        raise OfxError("The OFX file has no content.")
    if text[: tokens[0].start()].strip():
        raise OfxError("The OFX file is malformed (text before the first tag).")

    i = 0
    while i < len(tokens):
        token = tokens[i]
        closing, name = token.group(1) == "/", token.group(2).upper()
        following_end = tokens[i + 1].start() if i + 1 < len(tokens) else len(text)
        following = text[token.end() : following_end].strip()

        if closing:
            if following:
                raise OfxError(f"The OFX file is malformed (unexpected text after </{name}>).")
            if name not in [node.name for node in stack[1:]]:
                raise OfxError(f"The OFX file is malformed (</{name}> closes nothing).")
            while stack[-1].name != name:
                stack.pop()  # leaf elements that were written with an optional closing tag
            stack.pop()
        elif following:
            # A leaf element: its value runs to the next tag; an optional </NAME> may follow.
            stack[-1].children.append(_Node(name, value=_unescape_sgml(following)))
            if i + 1 < len(tokens) and tokens[i + 1].group(1) == "/" and tokens[i + 1].group(2).upper() == name:
                i += 1
        else:
            node = _Node(name)
            stack[-1].children.append(node)
            stack.append(node)
        i += 1

    if len(stack) != 1:
        raise OfxError(f"The OFX file is malformed (<{stack[-1].name}> is never closed).")
    ofx = root.find("OFX")
    if ofx is None or len(root.children) != 1:
        raise OfxError("The OFX file is malformed (missing <OFX> root).")
    return ofx


# --- OFX 2.x (XML) -----------------------------------------------------------------------------


def _parse_ofx2(data: bytes) -> Statement:
    declared = _XML_ENCODING.search(data[:200])
    if declared and declared.group(1).decode().lower() not in ("utf-8", "us-ascii", "iso-8859-1", "windows-1252"):
        raise OfxError("The file's text encoding isn't supported.")
    try:
        root = SafeET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException:
        raise OfxError("The OFX file contains declarations or entities, which aren't allowed.") from None
    except SafeET.ParseError as exc:
        raise OfxError(f"The OFX file isn't valid XML ({exc}).") from None
    if root.tag.upper() != "OFX":
        raise OfxError("The OFX file is malformed (missing <OFX> root).")
    return _statement_from_tree(_xml_to_node(root), "ofx2")


def _xml_to_node(element: Element) -> _Node:
    children = [_xml_to_node(child) for child in element]
    value = element.text.strip() if element.text and element.text.strip() and not children else None
    return _Node(element.tag.upper(), value=value, children=children)


# --- Shared statement extraction ---------------------------------------------------------------


def _statement_from_tree(ofx: _Node, fmt: str) -> Statement:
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
            statement.balance_date = _parse_date(ledgerbal.text("DTASOF"))
        except ValueError:
            statement.balance = statement.balance_date = None  # an unusable balance is just absent
    return statement


def _parse_transaction(row: _Node) -> ParsedTransaction:
    name = (row.text("NAME") or "").strip()
    memo = (row.text("MEMO") or "").strip()
    label = name if not memo or memo in name else f"{name} {memo}".strip()
    if not label:
        raise ValueError("missing label")
    return ParsedTransaction(
        fitid=(row.text("FITID") or "").strip() or None,
        date=_parse_date(row.text("DTPOSTED")),
        amount=_parse_amount(row.text("TRNAMT")),
        label=label,
    )


_AMOUNT = re.compile(r"^[+-]?\d+([.,]\d+)?$")


def _parse_amount(raw: str | None) -> Decimal:
    value = (raw or "").strip().replace(" ", "")
    if not _AMOUNT.match(value):
        raise ValueError(f"invalid amount {raw!r}")
    try:
        amount = Decimal(value.replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"invalid amount {raw!r}") from None
    if abs(amount) >= Decimal("1e12"):
        raise ValueError(f"amount out of range {raw!r}")
    return amount.quantize(Decimal("0.01"))


def _parse_date(raw: str | None) -> date:
    value = (raw or "").strip()
    if len(value) < 8 or not value[:8].isdigit():
        raise ValueError(f"invalid date {raw!r}")
    try:
        return date(int(value[:4]), int(value[4:6]), int(value[6:8]))
    except ValueError:
        raise ValueError(f"invalid date {raw!r}") from None
