from decimal import Decimal

from sqlalchemy import Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned

DEFAULT_LOW_BALANCE_BUFFER = Decimal("300.00")


class CashflowSettings(Owned, Base):
    """A user's cash flow settings. No row means the defaults."""

    __tablename__ = "cashflow_settings"
    __table_args__ = (UniqueConstraint("user_id", name="uq_cashflow_settings_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Pulse warns when a cash account is projected to go below this (and alerts below zero).
    low_balance_buffer: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=DEFAULT_LOW_BALANCE_BUFFER)
