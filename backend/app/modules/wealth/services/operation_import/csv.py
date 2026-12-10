"""Operations from a broker's CSV history export, read with a user-chosen layout
(schemas/operation_import.py's OperationCsvLayout).

Each row's type is the broker's own label ("Achat", "Dividende", "Frais de courtage"...), mapped
to an operation type by the layout; a label the layout doesn't map yet gets Croesus's guess, and
without one the row is rejected until the user maps it. Strict like the other CSV imports: a
value that doesn't fit the layout rejects its line, with the reason.
"""

import re

from app.modules.wealth.models.operation import OperationType
from app.modules.wealth.schemas.operation_import import (
    OperationCsvLayout,
    OperationCsvLayoutDraft,
    TypeChoice,
)
from app.modules.wealth.services.operation_import.statement import (
    MAX_OPERATIONS,
    OperationStatement,
    ParsedOperation,
    RejectedOperation,
    make_operation,
)
from app.modules.wealth.services.position_import.statement import (
    is_valid_isin,
    normalize_isin,
)
from app.platform.file_import.csv import (
    DATE_FORMATS,
    INSPECT_ROWS,
    CsvError,
    decode_csv,
    guess_delimiter,
    parse_date,
    parse_number,
    split_rows,
)

# Words a broker's type label starts with or contains, checked in this order ("frais" before
# "achat", so "Frais sur achat" is a fee). Matched on the casefolded label, accents kept.
_TYPE_HINTS: tuple[tuple[OperationType, tuple[str, ...]], ...] = (
    (OperationType.FEE, ("frais", "commission", "courtage", "droits de garde", "fee", "expense")),
    (OperationType.TAX, ("taxe", "impôt", "impot", "prélèvement", "prelevement", "csg", "ttf", "withholding", "tax")),
    (OperationType.DIVIDEND, ("dividende", "coupon", "dividend", "distribution", "acompte sur dividende")),
    (OperationType.INTEREST, ("intérêt", "interet", "interest")),
    (OperationType.SPLIT, ("division", "split", "regroupement")),
    (OperationType.BUY, ("achat", "souscription", "buy", "purchase", "acquisition")),
    (OperationType.SELL, ("vente", "cession", "rachat", "sell", "sale")),
    (OperationType.DEPOSIT, ("versement", "dépôt", "depot", "apport", "virement reçu", "deposit", "contribution")),
    (OperationType.WITHDRAWAL, ("retrait", "virement émis", "withdrawal")),
)


def guess_type(label: str) -> OperationType | None:
    text = label.strip().casefold()
    for type_, hints in _TYPE_HINTS:
        if any(re.search(rf"(^|\W){re.escape(hint)}", text) for hint in hints):
            return type_
    return None


def type_for(label: str, layout_labels: dict[str, TypeChoice]) -> tuple[TypeChoice | None, bool]:
    """The type a label's rows get, and whether it's Croesus's guess rather than the layout's."""
    if label in layout_labels:
        return layout_labels[label], False
    guess = guess_type(label)
    return guess, guess is not None


def _cell(row: list[str], index: int | None) -> str:
    return row[index].strip() if index is not None and index < len(row) else ""


def _read_row(row: list[str], layout: OperationCsvLayout, type_: OperationType, label: str) -> ParsedOperation:
    needed = layout.columns_needed()
    if len(row) < needed:
        raise ValueError(f"only {len(row)} columns, the layout needs {needed}")
    if type_ == OperationType.SPLIT:
        raise ValueError("splits can't be read from a CSV file (import them from OFX)")
    mark = layout.decimal_mark

    def number(column: int | None, what: str):
        raw = _cell(row, column)
        return parse_number(raw, mark, what) if raw else None

    isin = _cell(row, layout.isin_column)
    amount = number(layout.amount_column, "amount")
    if amount is None:
        raise ValueError("empty amount")
    return make_operation(
        day=parse_date(_cell(row, layout.date_column), layout.date_format),
        type_=type_,
        amount=amount,
        isin=normalize_isin(isin) if isin else None,
        symbol=_cell(row, layout.symbol_column) or None,
        name=_cell(row, layout.name_column) or None,
        quantity=number(layout.quantity_column, "quantity"),
        price=number(layout.price_column, "price"),
        fees=number(layout.fees_column, "fees"),
        label=label,
    )


def read_operations_csv(data: bytes, layout: OperationCsvLayout) -> OperationStatement:
    rows = split_rows(decode_csv(data), layout.delimiter)
    first_data_line = layout.skip_rows + (1 if layout.has_header else 0)
    numbered = [
        (line, row)
        for line, row in enumerate(rows[first_data_line:], start=first_data_line + 1)
        if any(cell.strip() for cell in row)
    ]
    if not numbered:
        raise CsvError("The file has no data rows with these settings (check the lines to skip and the header).")
    if len(numbered) > MAX_OPERATIONS:
        raise CsvError(f"The file has more than {MAX_OPERATIONS:,} rows. Export a shorter period.")

    statement = OperationStatement(format="csv", currency=None)
    for line, row in numbered:
        label = _cell(row, layout.type_column)
        if label:
            statement.label_counts[label] = statement.label_counts.get(label, 0) + 1
        try:
            if not label:
                raise ValueError("empty type")
            choice, _ = type_for(label, layout.type_labels)
            if choice is None:
                raise ValueError(f"type {label!r} isn't mapped")
            if choice == "ignore":
                statement.ignored_count += 1
                continue
            statement.operations.append(_read_row(row, layout, choice, label))
        except ValueError as exc:
            statement.rejected.append(RejectedOperation(index=line, reason=str(exc)))
    if not statement.operations and statement.rejected and not statement.ignored_count:
        first = statement.rejected[0]
        raise CsvError(f"No row could be read with these settings. Line {first.index}: {first.reason}.")
    return statement


# --- Guessing a layout -------------------------------------------------------------------------

_HEADER_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("date", ("date", "date d'opération", "date operation", "date de valeur", "trade date", "date opé")),
    ("isin", ("isin", "code isin")),
    ("fees", ("frais", "commission", "courtage", "fees")),
    ("quantity", ("quantité", "quantite", "qté", "qte", "quantity", "qty", "nombre", "units", "parts")),
    ("price", ("cours", "prix unitaire", "prix", "price", "unit price")),
    ("amount", ("montant net", "montant", "amount", "net amount", "total")),
    ("type", ("opération", "operation", "type", "nature", "sens", "libellé opération", "transaction")),
    ("symbol", ("symbole", "symbol", "ticker", "mnémo", "mnemo")),
    ("name", ("libellé", "libelle", "valeur", "titre", "instrument", "security", "name", "nom", "désignation", "produit")),
)


def _role_from_header(cell: str) -> str | None:
    text = cell.strip().casefold()
    for role, hints in _HEADER_HINTS:
        if any(text == hint or text.startswith((f"{hint} ", f"{hint}(")) for hint in hints):
            return role
    return None


def _all_parse(values: list[str], check) -> bool:
    filled = [v for v in values if v.strip()]
    if not filled:
        return False
    try:
        return all(check(v) is not False for v in filled)
    except ValueError:
        return False


def detect_operation_layout(text: str) -> OperationCsvLayoutDraft:
    """Best-effort guess at a layout, from the header's names and the values. Anything uncertain
    is left empty for the user to choose. Type labels are guessed per label when reading."""
    delimiter = guess_delimiter(text)
    rows = split_rows(text, delimiter)[: INSPECT_ROWS * 2]
    widths = [len(row) for row in rows if any(c.strip() for c in row)]
    if not widths:
        return OperationCsvLayoutDraft(delimiter=delimiter)
    modal = max(set(widths), key=widths.count)
    skip_rows = next(i for i, row in enumerate(rows) if len(row) == modal)
    table = rows[skip_rows:]
    roles = [_role_from_header(cell) for cell in table[0]]
    has_header = any(roles)
    sample = table[1:] if has_header else table
    columns = [[row[i] if i < len(row) else "" for row in sample] for i in range(modal)]

    draft = OperationCsvLayoutDraft(delimiter=delimiter, skip_rows=skip_rows, has_header=has_header)
    found = {role: i for i, role in reversed(list(enumerate(roles))) if role}
    draft.date_column = found.get("date")
    draft.type_column = found.get("type")
    draft.amount_column = found.get("amount")
    draft.name_column = found.get("name")
    draft.symbol_column = found.get("symbol")
    draft.quantity_column = found.get("quantity")
    draft.price_column = found.get("price")
    draft.fees_column = found.get("fees")
    draft.isin_column = found.get("isin", next(
        (i for i, values in enumerate(columns) if _all_parse(values, lambda v: is_valid_isin(v.strip().upper()))), None
    ))
    if draft.date_column is not None:
        draft.date_format = next(
            (f for f in DATE_FORMATS if _all_parse(columns[draft.date_column], lambda v, f=f: parse_date(v, f))), None
        )
    numeric = [columns[i] for i in (draft.amount_column, draft.quantity_column, draft.price_column) if i is not None]
    for mark in (",", "."):
        if numeric and all(_all_parse(values, lambda v, m=mark: parse_number(v, m)) for values in numeric):
            draft.decimal_mark = mark
            break
    return draft
