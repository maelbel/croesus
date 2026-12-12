"""Saved CSV layouts, shared by every kind of import (bank, positions, operations)."""

from collections.abc import Iterable
from typing import Any, Protocol

from pydantic import BaseModel


class SavedLayoutRow(Protocol):
    """A stored layout: the account it belongs to and its settings, as saved."""

    account_id: int
    settings: Any


def valid_layouts[Row: SavedLayoutRow, Settings: BaseModel](
    rows: Iterable[Row], settings: type[Settings]
) -> list[tuple[Row, Settings]]:
    """Each row with its settings read back; a layout saved by an older version with different
    rules no longer validates and is left out, so the next file starts over."""
    layouts = []
    for row in rows:
        try:
            layouts.append((row, settings.model_validate(row.settings)))
        except ValueError:
            continue
    return layouts
