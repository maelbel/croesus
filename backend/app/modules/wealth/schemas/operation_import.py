from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.wealth.models.operation import OperationType
from app.platform.file_import.csv import DateFormat, DecimalMark, Delimiter

TypeChoice = OperationType | Literal["ignore"]

_MAX_LABELS = 200
_MAX_LABEL = 100


class OperationCsvLayout(BaseModel):
    """How to read one broker's CSV history export. Columns are 0-based positions. Each row's type
    is the broker's label in `type_column`, mapped to an operation type (or ignored) by
    `type_labels`; the amount's sign comes from that type, whatever sign the broker writes."""

    delimiter: Delimiter
    decimal_mark: DecimalMark
    date_format: DateFormat
    skip_rows: int = Field(0, ge=0, le=50, description="Lines before the header (or the data)")
    has_header: bool = True
    date_column: int = Field(ge=0, le=200)
    type_column: int = Field(ge=0, le=200)
    amount_column: int = Field(ge=0, le=200)
    name_column: int | None = Field(None, ge=0, le=200)
    isin_column: int | None = Field(None, ge=0, le=200)
    symbol_column: int | None = Field(None, ge=0, le=200)
    quantity_column: int | None = Field(None, ge=0, le=200)
    price_column: int | None = Field(None, ge=0, le=200)
    fees_column: int | None = Field(None, ge=0, le=200)
    type_labels: dict[str, TypeChoice] = Field(
        default_factory=dict, description="The broker's type labels, each mapped to a type or ignored"
    )

    def _used(self) -> list[int]:
        optional = (
            self.name_column, self.isin_column, self.symbol_column,
            self.quantity_column, self.price_column, self.fees_column,
        )
        return [self.date_column, self.type_column, self.amount_column, *(c for c in optional if c is not None)]

    @model_validator(mode="after")
    def _check(self) -> "OperationCsvLayout":
        used = self._used()
        if len(used) != len(set(used)):
            raise ValueError("Each column can only have one role.")
        if len(self.type_labels) > _MAX_LABELS or any(len(label) > _MAX_LABEL for label in self.type_labels):
            raise ValueError(f"At most {_MAX_LABELS} type labels of {_MAX_LABEL} characters.")
        return self

    def columns_needed(self) -> int:
        return 1 + max(self._used())


class SavedOperationCsvLayout(BaseModel):
    """The layout an account's operations CSV files are read with, offered again for its next file."""

    account_id: int
    layout: OperationCsvLayout
    updated_at: datetime


class OperationCsvLayoutDraft(BaseModel):
    """Settings guessed from a file. Any of them may be missing: the user completes the layout."""

    delimiter: Delimiter | None = None
    decimal_mark: DecimalMark | None = None
    date_format: DateFormat | None = None
    skip_rows: int = 0
    has_header: bool = True
    date_column: int | None = None
    type_column: int | None = None
    amount_column: int | None = None
    name_column: int | None = None
    isin_column: int | None = None
    symbol_column: int | None = None
    quantity_column: int | None = None
    price_column: int | None = None
    fees_column: int | None = None
    type_labels: dict[str, TypeChoice] = Field(default_factory=dict)


class OperationFileInspection(BaseModel):
    """What a file is, and for a CSV file, what it looks like before choosing how to read it."""

    format: Literal["ofx", "csv"]
    rows: list[list[str]] = Field(default_factory=list, description="The first lines, split into cells")
    column_count: int = 0
    detected: OperationCsvLayoutDraft | None = None
    saved_layout: OperationCsvLayout | None = None
    saved_layout_fits: bool = False


class TypeLabelRead(BaseModel):
    """One of the broker's type labels in a CSV file, and the type its rows get."""

    label: str
    count: int
    type: TypeChoice | None = Field(description="The type its rows get; null when it still needs choosing")
    guessed: bool = Field(description="Croesus's guess, not yet confirmed by the user's layout")


class OperationPreviewRow(BaseModel):
    status: Literal["new", "duplicate", "rejected"]
    date: date | None
    type: OperationType | None
    name: str | None
    isin: str | None
    symbol: str | None
    asset_id: int | None = Field(description="The holding it concerns, when one matches")
    quantity: Decimal | None
    price: Decimal | None
    fees: Decimal | None
    amount: Decimal | None
    split_ratio: Decimal | None = None
    label: str | None
    reason: str | None = None


class OperationImportPreview(BaseModel):
    format: str
    currency: str | None
    new_count: int
    duplicate_count: int
    rejected_count: int
    ignored_count: int = Field(description="Rows whose type label is mapped to 'ignore'")
    rows: list[OperationPreviewRow]
    type_labels: list[TypeLabelRead] = Field(default_factory=list, description="CSV only")
    date_from: date | None
    date_to: date | None


class OperationImportRead(BaseModel):
    id: int
    account_id: int
    file_name: str
    format: str
    new_count: int
    duplicate_count: int
    rejected_count: int
    imported_at: datetime
    can_undo: bool
    undone_at: datetime | None
    removed_count: int | None


class OperationRead(BaseModel):
    id: int
    date: date
    type: OperationType
    asset_id: int | None
    isin: str | None
    symbol: str | None
    name: str | None
    quantity: Decimal | None
    price: Decimal | None
    fees: Decimal
    amount: Decimal
    split_ratio: Decimal | None
    label: str | None
    import_id: int | None


class OperationPage(BaseModel):
    items: list[OperationRead]
    total: int = Field(description="Operations matching the filter, all pages together")


class PeriodRead(BaseModel):
    """Income and costs over a period. Costs (fees, taxes) are positive amounts."""

    dividends: Decimal
    interest: Decimal
    fees: Decimal = Field(description="Fee operations plus the fees of buys and sales")
    taxes: Decimal
    realized_gains: Decimal = Field(description="Sales' proceeds less their PRU, priced sales only")
    unpriced_sales: int = Field(description="Sales of more than the ledger saw bought: left out of realized gains")


class IncomeCostsRead(BaseModel):
    first_operation: date | None = Field(description="Null when the account has no operations")
    last_12_months: PeriodRead
    since_start: PeriodRead = Field(description="Since the first operation")
