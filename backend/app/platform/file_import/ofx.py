"""Reading an OFX / QFX file into a tree of tags. What the tree holds (bank statements, investment
positions) is read by the module that imports it.

Two formats, one tree (`OfxNode`):
- OFX 1.x is SGML: a `KEY:VALUE` header, then tags where leaf elements usually have no closing
  tag (`<TRNAMT>-12.50`). Parsed with the strict tokenizer below — no general SGML/HTML parser,
  no entity expansion beyond the five predefined ones, no declarations.
- OFX 2.x is XML. Parsed with defusedxml, which refuses DTDs and entity declarations, so
  billion-laughs and external-entity files fail instead of expanding.
QFX is OFX with a few Intuit-specific tags, which are ignored.

A malformed file raises OfxError with a message meant for the user. File text is returned as-is;
escaping is the UI's job.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import Element

import defusedxml.ElementTree as SafeET
from defusedxml import DefusedXmlException

from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.uploads import MAX_FILE_BYTES


class OfxError(ImportFileError):
    """The OFX/QFX file can't be imported. The message is shown to the user as-is."""


@dataclass
class OfxNode:
    name: str
    value: str | None = None
    children: list["OfxNode"] = field(default_factory=list)

    def find(self, name: str) -> "OfxNode | None":
        for child in self.children:
            if child.name == name:
                return child
        return None

    def find_all(self, name: str) -> list["OfxNode"]:
        return [child for child in self.children if child.name == name]

    def text(self, name: str) -> str | None:
        node = self.find(name)
        return node.value if node is not None else None


@dataclass(frozen=True)
class OfxDocument:
    format: str  # "ofx1" or "ofx2"
    root: OfxNode  # the <OFX> element


# --- Decoding and format detection -------------------------------------------------------------

_XML_DECL = re.compile(rb"^\s*<\?xml[^>]*\?>", re.IGNORECASE)
_XML_ENCODING = re.compile(rb"encoding\s*=\s*[\"']([A-Za-z0-9._-]+)[\"']", re.IGNORECASE)


def looks_like_ofx(data: bytes) -> bool:
    """Whether the bytes are meant to be OFX/QFX (an XML declaration or an OFX 1.x header)."""
    head = data[:1024].lstrip(b"\xef\xbb\xbf")
    return bool(_XML_DECL.match(head)) or b"OFXHEADER:" in head.upper()


OFX_EXTENSIONS = (".ofx", ".qfx")


def is_ofx_file(data: bytes, file_name: str) -> bool:
    """OFX/QFX by content, or by an .ofx/.qfx name (so such a file that isn't really OFX is
    refused as OFX rather than misread as CSV). Everything else is treated as CSV."""
    return looks_like_ofx(data) or file_name.lower().endswith(OFX_EXTENSIONS)


def read_ofx(data: bytes) -> OfxDocument:
    if len(data) > MAX_FILE_BYTES:
        raise OfxError(f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    if not data.strip():
        raise OfxError("The file is empty.")
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]

    if _XML_DECL.match(data):
        return OfxDocument("ofx2", _read_ofx2(data))
    if b"OFXHEADER:" in data[:1024].upper():
        return OfxDocument("ofx1", _read_ofx1(data))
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


def _unescape_sgml(text: str) -> str:
    def replace(match: re.Match) -> str:
        entity = match.group(0)
        if entity in _SGML_ENTITIES:
            return _SGML_ENTITIES[entity]
        if entity.startswith("&#"):
            return chr(int(entity[2:-1]))
        raise OfxError("The file uses an unsupported entity.")

    return _SGML_ENTITY.sub(replace, text)


def _read_ofx1(data: bytes) -> OfxNode:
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
    return _build_sgml_tree(text)


def _build_sgml_tree(text: str) -> OfxNode:
    root = OfxNode("#root")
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
            stack[-1].children.append(OfxNode(name, value=_unescape_sgml(following)))
            if i + 1 < len(tokens) and tokens[i + 1].group(1) == "/" and tokens[i + 1].group(2).upper() == name:
                i += 1
        else:
            node = OfxNode(name)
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


def _read_ofx2(data: bytes) -> OfxNode:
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
    return _xml_to_node(root)


def _xml_to_node(element: Element) -> OfxNode:
    children = [_xml_to_node(child) for child in element]
    value = element.text.strip() if element.text and element.text.strip() and not children else None
    return OfxNode(element.tag.upper(), value=value, children=children)


# --- Values ------------------------------------------------------------------------------------


def parse_ofx_date(raw: str | None) -> date:
    value = (raw or "").strip()
    if len(value) < 8 or not value[:8].isdigit():
        raise ValueError(f"invalid date {raw!r}")
    try:
        return date(int(value[:4]), int(value[4:6]), int(value[6:8]))
    except ValueError:
        raise ValueError(f"invalid date {raw!r}") from None


_NUMBER = re.compile(r"^[+-]?\d+([.,]\d+)?$")


def parse_ofx_number(raw: str | None, what: str = "number") -> Decimal:
    """An OFX amount, price or quantity, as written (not rounded). `what` names it in errors."""
    value = (raw or "").strip().replace(" ", "")
    if not _NUMBER.match(value):
        raise ValueError(f"invalid {what} {raw!r}")
    try:
        number = Decimal(value.replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"invalid {what} {raw!r}") from None
    if abs(number) >= Decimal("1e12"):
        raise ValueError(f"{what} out of range {raw!r}")
    return number
