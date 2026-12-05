from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned

# Note on balance entries Croesus derives from repayments; anything else was entered by hand.
DERIVED_BALANCE_NOTE = "Derived from repayments"


class LiabilityBalance(Owned, Base):
    """A loan's remaining balance on a date, like a Valuation is for an account. Entries typed by
    hand are never changed by Croesus; derived ones (DERIVED_BALANCE_NOTE) are recomputed from
    the repayments after the latest manual entry."""

    __tablename__ = "liability_balances"

    id: Mapped[int] = mapped_column(primary_key=True)
    liability_id: Mapped[int] = mapped_column(ForeignKey("liabilities.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    note: Mapped[str | None] = mapped_column(String(200), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
