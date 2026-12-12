from datetime import date
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class MonthPlan(Owned, Base):
    """What a user plans to spend in one month on an envelope, or on everything else (no envelope).

    A month without its own row uses the latest earlier one, so a new month starts from the
    previous month's plan (see services/month_plan.py).
    """

    __tablename__ = "budget_month_plans"
    # envelope_id is NULL for "everything else": that row's uniqueness is kept by the code.
    __table_args__ = (UniqueConstraint("user_id", "envelope_id", "month", name="uq_budget_month_plans"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # ON DELETE CASCADE: an envelope going takes its plans along.
    envelope_id: Mapped[int | None] = mapped_column(
        ForeignKey("envelopes.id", ondelete="CASCADE"), index=True, default=None
    )
    month: Mapped[date] = mapped_column(Date)  # the month's first day
    # None: not budgeted that month ("everything else" only; an envelope's target can be unset).
    planned: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)
