import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class BenchmarkKind(str, enum.Enum):
    INDEX = "index"  # one of the indexes Insights offers, by key (see benchmark.INDEXES)
    SYMBOL = "symbol"  # any Yahoo Finance symbol
    RATE = "rate"  # an expected yearly return


class InsightsSettings(Owned, Base):
    """What a user compares their investments with. No row means the default (MSCI World)."""

    __tablename__ = "insights_settings"
    __table_args__ = (UniqueConstraint("user_id", name="uq_insights_settings_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    benchmark_kind: Mapped[BenchmarkKind] = mapped_column(Enum(BenchmarkKind))
    benchmark_symbol: Mapped[str | None] = mapped_column(String(30), default=None)
    benchmark_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), default=None)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
