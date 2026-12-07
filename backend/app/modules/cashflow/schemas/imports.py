from datetime import date as DateValue
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

CheckStatus = Literal["matched", "mismatch", "no_anchor", "no_file_balance"]


class ReconciliationRead(BaseModel):
    """How a bank file's closing balance compares with the ledger on that day. `no_anchor`
    means the account has no manual value to start the ledger from; `file_balance` can be saved
    as one."""

    status: CheckStatus
    file_balance: Decimal | None = None
    file_balance_date: DateValue | None = None
    ledger_balance: Decimal | None = None
    difference: Decimal | None = None
    import_id: int | None = None


class PreviewRow(BaseModel):
    status: Literal["new", "duplicate", "rejected"]
    date: DateValue | None
    amount: Decimal | None
    label: str | None
    reason: str | None = None


class ImportPreview(BaseModel):
    format: str
    currency: str | None
    new_count: int
    duplicate_count: int
    rejected_count: int
    rows: list[PreviewRow]
    reconciliation: ReconciliationRead


class ImportRead(BaseModel):
    id: int
    account_id: int
    file_name: str
    format: str
    new_count: int
    duplicate_count: int
    rejected_count: int
    balance: Decimal | None
    balance_date: DateValue | None
    imported_at: datetime
    can_undo: bool
    check_status: CheckStatus | None = Field(
        description="The balance check when the import was confirmed; null for imports made before it was kept"
    )
    check_difference: Decimal | None = Field(description="File balance minus ledger, for a mismatch")
    undone_at: datetime | None = Field(description="When the import was undone; null while it stands")
    removed_count: int | None = Field(description="Transactions removed by undoing it")
