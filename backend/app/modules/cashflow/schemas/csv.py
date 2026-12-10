from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.platform.file_import.csv import DecimalMark, Delimiter

__all__ = ["CsvLayout", "CsvLayoutDraft", "DateFormat", "DecimalMark", "Delimiter", "FileInspection", "SavedCsvLayout"]

DateFormat = Literal["dd/mm/yyyy", "dd-mm-yyyy", "dd.mm.yyyy", "dd/mm/yy", "yyyy-mm-dd", "mm/dd/yyyy"]


class CsvLayout(BaseModel):
    """How to read one bank's CSV export. Columns are 0-based positions.

    The amount is either one signed column, or a debit and a credit column (debits become
    negative, whatever sign the bank writes them with).
    """

    delimiter: Delimiter
    decimal_mark: DecimalMark
    date_format: DateFormat
    skip_rows: int = Field(0, ge=0, le=50, description="Lines before the header (or the data)")
    has_header: bool = True
    date_column: int = Field(ge=0, le=200)
    label_columns: list[int] = Field(min_length=1, max_length=5)
    amount_column: int | None = Field(None, ge=0, le=200)
    debit_column: int | None = Field(None, ge=0, le=200)
    credit_column: int | None = Field(None, ge=0, le=200)
    balance_column: int | None = Field(None, ge=0, le=200)

    @model_validator(mode="after")
    def _check_columns(self) -> "CsvLayout":
        signed = self.amount_column is not None
        split = self.debit_column is not None or self.credit_column is not None
        if signed == split:
            raise ValueError("Choose either one amount column, or a debit and a credit column.")
        if split and (self.debit_column is None or self.credit_column is None):
            raise ValueError("Choose both a debit and a credit column.")
        if any(column < 0 or column > 200 for column in self.label_columns):
            raise ValueError("Label columns must be between 0 and 200.")
        used = [
            self.date_column,
            *self.label_columns,
            *(c for c in (self.amount_column, self.debit_column, self.credit_column, self.balance_column) if c is not None),
        ]
        if len(used) != len(set(used)):
            raise ValueError("Each column can only have one role.")
        return self

    def columns_needed(self) -> int:
        return 1 + max(
            self.date_column,
            *self.label_columns,
            *(c for c in (self.amount_column, self.debit_column, self.credit_column, self.balance_column) if c is not None),
        )


class CsvLayoutDraft(BaseModel):
    """Settings guessed from a file. Any of them may be missing: the user completes the layout."""

    delimiter: Delimiter | None = None
    decimal_mark: DecimalMark | None = None
    date_format: DateFormat | None = None
    skip_rows: int = 0
    has_header: bool = True
    date_column: int | None = None
    label_columns: list[int] = Field(default_factory=list)
    amount_column: int | None = None
    debit_column: int | None = None
    credit_column: int | None = None
    balance_column: int | None = None


class FileInspection(BaseModel):
    """What a file is, and for a CSV file, what it looks like before choosing how to read it."""

    format: Literal["ofx", "csv"]
    rows: list[list[str]] = Field(default_factory=list, description="The first lines, split into cells")
    column_count: int = 0
    detected: CsvLayoutDraft | None = None
    saved_layout: CsvLayout | None = None
    saved_layout_fits: bool = False


class SavedCsvLayout(BaseModel):
    """The layout an account's CSV files are read with, offered again for its next file."""

    account_id: int
    layout: CsvLayout
    updated_at: datetime
