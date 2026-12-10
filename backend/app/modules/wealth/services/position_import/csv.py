"""Positions from a broker's CSV export, read with a user-chosen layout (schemas/position_import.py's
PositionCsvLayout). Strict like the bank CSV import: a value that doesn't fit the layout rejects
its line, with the reason, rather than being guessed at. Summary lines ("Total") are rejected the
same way and shown in the review.
"""

from app.modules.wealth.schemas.position_import import (
    PositionCsvLayout,
    PositionCsvLayoutDraft,
)
from app.modules.wealth.services.position_import.statement import (
    MAX_POSITIONS,
    ParsedPosition,
    PositionStatement,
    RejectedPosition,
    is_valid_isin,
    make_position,
    normalize_isin,
)
from app.platform.file_import.csv import (
    INSPECT_ROWS,
    CsvError,
    decode_csv,
    guess_delimiter,
    parse_number,
    split_rows,
)


def _cell(row: list[str], index: int | None) -> str:
    return row[index].strip() if index is not None and index < len(row) else ""


def _read_row(row: list[str], layout: PositionCsvLayout) -> ParsedPosition | None:
    needed = layout.columns_needed()
    if len(row) < needed:
        raise ValueError(f"only {len(row)} columns, the layout needs {needed}")
    isin = _cell(row, layout.isin_column)
    price = _cell(row, layout.price_column)
    return make_position(
        name=_cell(row, layout.name_column),
        isin=normalize_isin(isin) if isin else None,
        symbol=_cell(row, layout.symbol_column) or None,
        quantity=parse_number(_cell(row, layout.quantity_column), layout.decimal_mark, "quantity"),
        unit_cost=parse_number(_cell(row, layout.unit_cost_column), layout.decimal_mark, "unit cost"),
        price=parse_number(price, layout.decimal_mark, "price") if price else None,
    )


def read_positions_csv(data: bytes, layout: PositionCsvLayout) -> PositionStatement:
    rows = split_rows(decode_csv(data), layout.delimiter)
    first_data_line = layout.skip_rows + (1 if layout.has_header else 0)
    numbered = [
        (line, row)
        for line, row in enumerate(rows[first_data_line:], start=first_data_line + 1)
        if any(cell.strip() for cell in row)
    ]
    if not numbered:
        raise CsvError("The file has no data rows with these settings (check the lines to skip and the header).")
    if len(numbered) > MAX_POSITIONS:
        raise CsvError(f"The file has more than {MAX_POSITIONS:,} rows.")

    statement = PositionStatement(format="csv", currency=None)
    for line, row in numbered:
        try:
            position = _read_row(row, layout)
        except ValueError as exc:
            statement.rejected.append(RejectedPosition(index=line, reason=str(exc)))
            continue
        if position is not None:
            statement.positions.append(position)
    if not statement.positions and statement.rejected:
        first = statement.rejected[0]
        raise CsvError(f"No row could be read with these settings. Line {first.index}: {first.reason}.")
    return statement


# --- Guessing a layout -------------------------------------------------------------------------

# Checked in this order, so "prix de revient" is a unit cost before "prix" is a price, and a
# market value column isn't taken for a name or a price.
_HEADER_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("isin", ("isin", "code isin")),
    ("market_value", ("valorisation", "valeur de marché", "valeur de marche", "montant", "market value", "total")),
    ("unit_cost", (
        "pru", "prix de revient", "prix revient", "cours de revient", "prix moyen", "prix d'achat",
        "unit cost", "average cost", "avg cost", "cost basis",
    )),
    ("quantity", ("quantité", "quantite", "qté", "qte", "quantity", "qty", "nombre", "units", "parts")),
    ("price", ("dernier cours", "cours", "price", "last price", "prix", "market price")),
    ("symbol", ("symbole", "symbol", "ticker", "mnémo", "mnemo", "code")),
    ("name", (
        "libellé", "libelle", "nom", "name", "valeur", "titre", "instrument", "security", "désignation",
        "designation", "description", "produit",
    )),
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


def detect_position_layout(text: str) -> PositionCsvLayoutDraft:
    """Best-effort guess at a layout, from the header's names and the values. Anything uncertain
    is left empty for the user to choose."""
    delimiter = guess_delimiter(text)
    rows = split_rows(text, delimiter)[: INSPECT_ROWS * 2]
    widths = [len(row) for row in rows if any(c.strip() for c in row)]
    if not widths:
        return PositionCsvLayoutDraft(delimiter=delimiter)
    modal = max(set(widths), key=widths.count)
    skip_rows = next(i for i, row in enumerate(rows) if len(row) == modal)
    table = rows[skip_rows:]
    roles = [_role_from_header(cell) for cell in table[0]]
    has_header = any(roles)
    sample = table[1:] if has_header else table
    columns = [[row[i] if i < len(row) else "" for row in sample] for i in range(modal)]

    draft = PositionCsvLayoutDraft(delimiter=delimiter, skip_rows=skip_rows, has_header=has_header)
    found = {role: i for i, role in reversed(list(enumerate(roles))) if role}
    isin_by_value = next(
        (i for i, values in enumerate(columns) if _all_parse(values, lambda v: is_valid_isin(v.strip().upper()))), None
    )
    draft.isin_column = found.get("isin", isin_by_value)
    draft.name_column = found.get("name")
    draft.symbol_column = found.get("symbol")
    draft.quantity_column = found.get("quantity")
    draft.unit_cost_column = found.get("unit_cost")
    draft.price_column = found.get("price")

    numeric = [columns[i] for i in (draft.quantity_column, draft.unit_cost_column, draft.price_column) if i is not None]
    for mark in (",", "."):
        if numeric and all(_all_parse(values, lambda v, m=mark: parse_number(v, m)) for values in numeric):
            draft.decimal_mark = mark
            break
    return draft
