from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PriceSeries(Base):
    """One symbol whose daily closes are kept in PriceHistory — see services/price_history.py.

    Shared by every owner, like PriceCache: market prices aren't anyone's data. `first_date` is
    how far back the stored closes go, `fetched_at` when Yahoo was last asked (at most once a day).
    """

    __tablename__ = "price_series"

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(30), unique=True)
    currency: Mapped[str] = mapped_column(String(3))
    first_date: Mapped[date] = mapped_column(Date)
    fetched_at: Mapped[datetime] = mapped_column(DateTime)


class PriceHistory(Base):
    """A symbol's close on one trading day, in its series' currency."""

    __tablename__ = "price_history"
    __table_args__ = (UniqueConstraint("symbol", "date", name="uq_price_history_symbol_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(30), index=True)
    date: Mapped[date] = mapped_column(Date)
    close: Mapped[Decimal] = mapped_column(Numeric(20, 8))
