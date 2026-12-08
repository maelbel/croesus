import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, DateTime, Enum, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class BenchmarkKind(str, enum.Enum):
    INDEX = "index"  # one of the indexes Insights offers, by key (see benchmark.INDEXES)
    SYMBOL = "symbol"  # any Yahoo Finance symbol
    RATE = "rate"  # an expected yearly return


class InsightsSettings(Owned, Base):
    """A user's Insights choices: what investments are compared with (no row: MSCI World), and
    which wrappers they're eligible for or don't want to hear about."""

    __tablename__ = "insights_settings"
    __table_args__ = (UniqueConstraint("user_id", name="uq_insights_settings_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    benchmark_kind: Mapped[BenchmarkKind] = mapped_column(Enum(BenchmarkKind), default=BenchmarkKind.INDEX)
    benchmark_symbol: Mapped[str | None] = mapped_column(String(30), default=None)
    benchmark_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), default=None)
    # The LEP is income-tested and the app doesn't know your income: you say whether you qualify.
    lep_eligible: Mapped[bool] = mapped_column(Boolean, default=False)
    # Wrappers marked "Not for me", by key (see wrappers.WRAPPERS).
    hidden_wrappers: Mapped[list] = mapped_column(JSON, default=list)
    # The net worth projection: a target, and your own monthly saving and yearly return (none: the
    # Cash flow average and 3%).
    projection_target: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)
    projection_saving: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)
    projection_return: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), default=None)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
