import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Enum, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned
from app.modules.wealth.models.currency import Currency


class LiabilityType(str, enum.Enum):
    MORTGAGE = "mortgage"
    CONSUMER_LOAN = "consumer_loan"
    OTHER = "other"


class Liability(Owned, Base):
    __tablename__ = "liabilities"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    type: Mapped[LiabilityType] = mapped_column(Enum(LiabilityType))
    currency: Mapped[Currency] = mapped_column(Enum(Currency), default=Currency.EUR)
    initial_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    remaining_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    monthly_payment: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), default=None
    )
    interest_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 3), default=None)
    start_date: Mapped[date | None] = mapped_column(Date, default=None)
    end_date: Mapped[date | None] = mapped_column(Date, default=None)
    # The account holding what the loan paid for (the flat a mortgage bought, the car…), if any.
    # Visible, read-only, to the other members of the owner's household (#205).
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    linked_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL"), default=None, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )
