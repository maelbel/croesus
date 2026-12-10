import enum
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.ownership import Owned

if TYPE_CHECKING:
    from app.modules.wealth.models.account import Account


class AssetClass(str, enum.Enum):
    STOCK = "stock"
    ETF = "etf"
    CRYPTO = "crypto"
    FUND = "fund"
    OTHER = "other"


class Asset(Owned, Base):
    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    name: Mapped[str] = mapped_column(String(255))
    symbol: Mapped[str | None] = mapped_column(String(20), default=None)
    # The security's ISIN, as a broker file gives it; position imports match holdings on it first.
    isin: Mapped[str | None] = mapped_column(String(12), default=None, index=True)
    asset_class: Mapped[AssetClass] = mapped_column(Enum(AssetClass))
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    current_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), default=None)
    price_updated_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    account: Mapped["Account"] = relationship(back_populates="assets")
