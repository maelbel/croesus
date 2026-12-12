import enum
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, DateTime, Enum, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.ownership import Owned
from app.modules.wealth.models.currency import Currency

if TYPE_CHECKING:
    from app.modules.wealth.models.asset import Asset
    from app.modules.wealth.models.valuation import Valuation


class AccountType(str, enum.Enum):
    CHECKING = "checking"
    REGULATED_SAVINGS = "regulated_savings"  # French regulated savings accounts (Livret A, LDDS, LEP...)
    PEA = "pea"  # French equity savings plan
    LIFE_INSURANCE = "life_insurance"  # French "assurance-vie" wrapper
    PER = "per"  # French retirement savings plan ("plan d'épargne retraite")
    BROKERAGE = "brokerage"  # Standard brokerage account
    CRYPTO = "crypto"
    REAL_ESTATE = "real_estate"
    SCPI = "scpi"
    OTHER = "other"


class SavingsKind(str, enum.Enum):
    """Which regulated savings account this is: each has its own legal deposit ceiling."""

    LIVRET_A = "livret_a"
    LDDS = "ldds"
    LEP = "lep"
    OTHER = "other"


class Account(Owned, Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    type: Mapped[AccountType] = mapped_column(Enum(AccountType))
    currency: Mapped[Currency] = mapped_column(Enum(Currency), default=Currency.EUR)
    institution: Mapped[str | None] = mapped_column(String(255), default=None)
    opened_at: Mapped[date | None] = mapped_column(Date, default=None)
    # Only meaningful for a regulated savings account (see SavingsKind).
    savings_kind: Mapped[SavingsKind | None] = mapped_column(Enum(SavingsKind), default=None)
    is_emergency_fund: Mapped[bool] = mapped_column(Boolean, default=False)
    # Visible, read-only, to the other members of the owner's household (#205).
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    emergency_fund_target: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), default=None
    )
    notes: Mapped[str | None] = mapped_column(Text, default=None)
    # Holdings computed from the operations ledger (#188): set only after reviewing them, through
    # the derived-holdings routes, never by an account update.
    holdings_from_operations: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    valuations: Mapped[list["Valuation"]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )
    assets: Mapped[list["Asset"]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )
