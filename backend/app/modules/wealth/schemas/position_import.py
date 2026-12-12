from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.wealth.models.asset import AssetClass
from app.platform.file_import.csv import DecimalMark, Delimiter

_COLUMN = Field(ge=0, le=200)
_OPTIONAL_COLUMN = Field(None, ge=0, le=200)


class PositionCsvLayout(BaseModel):
    """How to read one broker's CSV positions export. Columns are 0-based positions. A holding is
    identified by its ISIN, its symbol or its name (in that order when matching), so the name is
    always needed and an ISIN or symbol column is optional."""

    delimiter: Delimiter
    decimal_mark: DecimalMark
    skip_rows: int = Field(0, ge=0, le=50, description="Lines before the header (or the data)")
    has_header: bool = True
    name_column: int = _COLUMN
    isin_column: int | None = _OPTIONAL_COLUMN
    symbol_column: int | None = _OPTIONAL_COLUMN
    quantity_column: int = _COLUMN
    unit_cost_column: int = Field(ge=0, le=200, description="Average unit cost (PRU)")
    price_column: int | None = Field(None, ge=0, le=200, description="Market price, used until prices are fetched")

    def _used(self) -> list[int]:
        optional = (self.isin_column, self.symbol_column, self.price_column)
        return [self.name_column, self.quantity_column, self.unit_cost_column, *(c for c in optional if c is not None)]

    @model_validator(mode="after")
    def _check_columns(self) -> "PositionCsvLayout":
        used = self._used()
        if len(used) != len(set(used)):
            raise ValueError("Each column can only have one role.")
        return self

    def columns_needed(self) -> int:
        return 1 + max(self._used())


class SavedPositionCsvLayout(BaseModel):
    """The layout an account's positions CSV files are read with, offered again for its next file."""

    account_id: int
    layout: PositionCsvLayout
    updated_at: datetime


class PositionCsvLayoutDraft(BaseModel):
    """Settings guessed from a file. Any of them may be missing: the user completes the layout."""

    delimiter: Delimiter | None = None
    decimal_mark: DecimalMark | None = None
    skip_rows: int = 0
    has_header: bool = True
    name_column: int | None = None
    isin_column: int | None = None
    symbol_column: int | None = None
    quantity_column: int | None = None
    unit_cost_column: int | None = None
    price_column: int | None = None


class PositionFileInspection(BaseModel):
    """What a file is, and for a CSV file, what it looks like before choosing how to read it."""

    format: Literal["ofx", "csv"]
    rows: list[list[str]] = Field(default_factory=list, description="The first lines, split into cells")
    column_count: int = 0
    detected: PositionCsvLayoutDraft | None = None
    saved_layout: PositionCsvLayout | None = None
    saved_layout_fits: bool = False


class HoldingChange(BaseModel):
    """One holding in the file, and what saving does to it."""

    status: Literal["added", "changed", "unchanged"]
    asset_id: int | None = Field(description="The holding it updates; null when it is added")
    matched_by: Literal["isin", "symbol", "name"] | None
    name: str
    isin: str | None
    symbol: str | None
    asset_class: AssetClass
    quantity: Decimal
    unit_cost: Decimal
    unit_cost_from_price: bool = Field(
        description="The file gives no unit cost, so a new holding's cost is set to the file's price"
    )
    price: Decimal | None = Field(description="The file's price, used until prices are fetched")
    previous_quantity: Decimal | None
    previous_unit_cost: Decimal | None
    unpriced: bool = Field(description="No market price can be fetched for it: it has an ISIN but no symbol")


class MissingHolding(BaseModel):
    """A holding of the account that isn't in the file. Removed only if the user ticks it."""

    asset_id: int
    name: str
    isin: str | None
    symbol: str | None
    quantity: Decimal


class RejectedPosition(BaseModel):
    reason: str


class PositionImportPreview(BaseModel):
    format: str
    currency: str | None
    added_count: int
    changed_count: int
    unchanged_count: int
    rejected_count: int
    holdings: list[HoldingChange]
    missing: list[MissingHolding]
    rejected: list[RejectedPosition]


class PositionImportRead(BaseModel):
    id: int
    account_id: int
    file_name: str
    format: str
    added_count: int
    changed_count: int
    removed_count: int
    unchanged_count: int
    rejected_count: int
    imported_at: datetime
    can_undo: bool
    undone_at: datetime | None
