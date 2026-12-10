import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class OperationType(str, enum.Enum):
    BUY = "buy"
    SELL = "sell"
    DIVIDEND = "dividend"
    INTEREST = "interest"
    FEE = "fee"
    TAX = "tax"
    DEPOSIT = "deposit"
    WITHDRAWAL = "withdrawal"
    SPLIT = "split"


class InvestmentOperation(Owned, Base):
    """One operation on an investment account, imported from the broker's history: a buy, a sale,
    income, a cost, money paid in or out, or a split. The security is kept as the file names it
    (`isin`, `symbol`, `name`), with `asset_id` once it matches one of the account's holdings.
    `amount` is the signed cash effect on the account (a buy is negative); `fees` are those of a
    buy or a sale, already in its amount. `dedup_key` identifies the row across imports (the
    broker's FITID, or a hash), so a file imported twice adds nothing the second time."""

    __tablename__ = "investment_operations"
    __table_args__ = (
        UniqueConstraint("account_id", "dedup_key", name="uq_investment_operations_account_dedup_key"),
        Index("ix_investment_operations_account_date", "account_id", "date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    import_id: Mapped[int | None] = mapped_column(ForeignKey("operation_imports.id", ondelete="SET NULL"), default=None)
    date: Mapped[date] = mapped_column(Date)
    type: Mapped[OperationType] = mapped_column(Enum(OperationType))
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"), default=None)
    isin: Mapped[str | None] = mapped_column(String(12), default=None)
    symbol: Mapped[str | None] = mapped_column(String(20), default=None)
    name: Mapped[str | None] = mapped_column(String(255), default=None)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), default=None)
    price: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), default=None)
    fees: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal(0))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    split_ratio: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), default=None)
    label: Mapped[str | None] = mapped_column(String(255), default=None)
    dedup_key: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OperationImport(Owned, Base):
    """One confirmed operations import. The file itself is never stored, only these counts. An
    undone import stays, with `undone_at` set and its operations removed."""

    __tablename__ = "operation_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    file_name: Mapped[str] = mapped_column(String(255))
    format: Mapped[str] = mapped_column(String(10))
    new_count: Mapped[int] = mapped_column(Integer)
    duplicate_count: Mapped[int] = mapped_column(Integer)
    rejected_count: Mapped[int] = mapped_column(Integer)
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    removed_count: Mapped[int | None] = mapped_column(Integer, default=None)


class OperationCsvLayout(Owned, Base):
    """The last CSV layout used to import operations into an account (schemas/operation_import.py's
    OperationCsvLayout, with its type labels), offered again for that account's next file."""

    __tablename__ = "operation_csv_layouts"
    __table_args__ = (UniqueConstraint("account_id", name="uq_operation_csv_layouts_account_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    settings: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
