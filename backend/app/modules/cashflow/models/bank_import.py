from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class Import(Owned, Base):
    """One confirmed bank file import. The file itself is never stored, only these counts, the
    balance it reported (to reconcile against the ledger) and how that check came out when it
    was confirmed. An undone import stays, with `undone_at` set and its transactions removed."""

    __tablename__ = "imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    file_name: Mapped[str] = mapped_column(String(255))
    format: Mapped[str] = mapped_column(String(10))
    new_count: Mapped[int] = mapped_column(Integer)
    duplicate_count: Mapped[int] = mapped_column(Integer)
    rejected_count: Mapped[int] = mapped_column(Integer)
    balance: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)
    balance_date: Mapped[date | None] = mapped_column(Date, default=None)
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    # services/ledger.py's Reconciliation status ("matched", "mismatch", "no_anchor",
    # "no_file_balance") and difference, at confirm time; null for imports made before they were kept.
    check_status: Mapped[str | None] = mapped_column(String(20), default=None)
    check_difference: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    removed_count: Mapped[int | None] = mapped_column(Integer, default=None)
