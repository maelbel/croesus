from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.wealth.models.account import AccountType
from app.modules.wealth.models.currency import Currency
from app.platform.file_import.csv import DateFormat, DecimalMark, Delimiter

_OPTIONAL_COLUMN = Field(None, ge=0, le=200)
MAX_LABEL = 200

Shape = Literal["rows", "columns"]


class ValuationLayout(BaseModel):
    """How to read a spreadsheet of valuations (#174). Columns are 0-based positions.

    - "rows": one row per value, with a date, an account and a value column (and an optional
      currency column).
    - "columns": a date column, then one column per account, named in the header row.

    `accounts` maps each account as the file names it (the account column's text, or a column's
    header) to one of the user's account ids, or to null to skip it. CSV files need a delimiter
    and a date format. In an XLSX file, real dates and numbers need neither; the date format and
    decimal mark read those written as text."""

    shape: Shape
    sheet: str | None = Field(None, max_length=255, description="XLSX: the sheet to read")
    delimiter: Delimiter | None = None
    decimal_mark: DecimalMark = ","
    date_format: DateFormat | None = None
    skip_rows: int = Field(0, ge=0, le=50, description="Lines before the header (or the data)")
    has_header: bool = True
    date_column: int = Field(ge=0, le=200)
    account_column: int | None = _OPTIONAL_COLUMN
    value_column: int | None = _OPTIONAL_COLUMN
    currency_column: int | None = _OPTIONAL_COLUMN
    accounts: dict[str, int | None] = Field(default_factory=dict, max_length=200)

    def _used(self) -> list[int]:
        optional = (self.account_column, self.value_column, self.currency_column)
        return [self.date_column, *(column for column in optional if column is not None)]

    @model_validator(mode="after")
    def _check(self) -> "ValuationLayout":
        used = self._used()
        if len(used) != len(set(used)):
            raise ValueError("Each column can only have one role.")
        if self.shape == "rows" and (self.account_column is None or self.value_column is None):
            raise ValueError("One row per value needs an account column and a value column.")
        if self.shape == "columns":
            if not self.has_header:
                raise ValueError("One column per account needs a header row naming the accounts.")
            if len(used) > 1:
                raise ValueError("One column per account only takes a date column; the others are accounts.")
        if any(len(label) > MAX_LABEL for label in self.accounts):
            raise ValueError(f"An account name is longer than {MAX_LABEL} characters.")
        return self

    def columns_needed(self) -> int:
        return 1 + max(self._used())


class ValuationLayoutDraft(BaseModel):
    """Settings guessed from a file. Any of them may be missing: the user completes the layout."""

    shape: Shape | None = None
    delimiter: Delimiter | None = None
    decimal_mark: DecimalMark | None = None
    date_format: DateFormat | None = None
    skip_rows: int = 0
    has_header: bool = True
    date_column: int | None = None
    account_column: int | None = None
    value_column: int | None = None
    currency_column: int | None = None


class AccountChoice(BaseModel):
    """An account a spreadsheet can be imported into: one of the user's own."""

    id: int
    name: str
    type: AccountType
    currency: Currency


class ValuationFileInspection(BaseModel):
    """What a file is and what it looks like, before choosing how to read it."""

    format: Literal["csv", "xlsx"]
    sheets: list[str] = Field(default_factory=list, description="XLSX: every sheet's name")
    sheet: str | None = Field(None, description="XLSX: the sheet shown")
    rows: list[list[str]] = Field(description="The first lines, split into cells; dates as YYYY-MM-DD")
    column_count: int
    detected: ValuationLayoutDraft
    saved_layout: ValuationLayout | None = None
    saved_layout_fits: bool = False
    accounts: list[AccountChoice] = Field(description="The accounts values can be imported into")


class ValueChange(BaseModel):
    """One value read from the file, and what saving does with it."""

    status: Literal["added", "changed", "unchanged", "skipped"] = Field(
        description="skipped: it would change an existing value, and existing values are kept"
    )
    account_id: int
    date: date
    value: Decimal = Field(description="The value saved, rounded to 2 decimals")
    file_value: Decimal = Field(description="The value as the file has it, before rounding")
    previous_value: Decimal | None = Field(description="The day's value it changes; null when added")
    replaces_computed: Decimal | None = Field(
        description="The day's value calculated from holdings or transactions, which it takes precedence over"
    )


class RejectedValue(BaseModel):
    reason: str


class ValuationImportPreview(BaseModel):
    format: Literal["csv", "xlsx"]
    sheet: str | None
    labels: list[str] = Field(description="Every account name the file has, in the order found")
    unmapped: list[str] = Field(description="Account names that aren't mapped to an account or skipped")
    added_count: int
    changed_count: int
    unchanged_count: int
    skipped_count: int
    rejected_count: int
    values: list[ValueChange]
    rejected: list[RejectedValue]


class ValuationImportRead(BaseModel):
    id: int
    account_ids: list[int]
    file_name: str
    format: str
    added_count: int
    changed_count: int
    unchanged_count: int
    skipped_count: int
    rejected_count: int
    imported_at: datetime
    can_undo: bool
    undone_at: datetime | None
