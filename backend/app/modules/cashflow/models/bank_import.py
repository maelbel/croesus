from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class Import(Owned, Base):
    """One confirmed bank file import. The file itself is never stored, only these counts and
    the balance it reported (to reconcile against the ledger)."""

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
