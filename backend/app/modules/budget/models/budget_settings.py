from decimal import Decimal

from sqlalchemy import Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class BudgetSettings(Owned, Base):
    """A user's budget-wide settings. No row means none set."""

    __tablename__ = "budget_settings"
    __table_args__ = (UniqueConstraint("user_id", name="uq_budget_settings_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Monthly budget for day-to-day spending outside the envelopes filled by categories.
    # None: that spending isn't budgeted, and "left to spend" only follows the envelopes.
    everything_else_monthly: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)
