import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class LabelOperator(str, enum.Enum):
    CONTAINS = "contains"
    STARTS_WITH = "starts_with"
    REGEX = "regex"


class Rule(Owned, Base):
    """Sets a category on transactions that match. Rules are tried in `position` order and the
    first match wins; a category set by hand is never changed by a rule."""

    __tablename__ = "rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    label_operator: Mapped[LabelOperator] = mapped_column(Enum(LabelOperator))
    label_value: Mapped[str] = mapped_column(String(200))
    amount_min: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)
    amount_max: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), default=None
    )
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
