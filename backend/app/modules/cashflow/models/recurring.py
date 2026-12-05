import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Integer, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class RecurringInterval(str, enum.Enum):
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class RecurringKind(str, enum.Enum):
    INCOME = "income"
    EXPENSE = "expense"


class RecurringStatus(str, enum.Enum):
    SUGGESTED = "suggested"  # found by detection, waiting for the user
    CONFIRMED = "confirmed"  # counts in upcoming bills, projections and "left to spend"
    DISMISSED = "dismissed"  # "not recurring": kept so it's never suggested again


class Recurring(Owned, Base):
    """A payment expected to repeat: a bill, a subscription, a salary.

    The schedule is `interval` plus an anchor: the weekday (0 = Monday) for weekly, the day of
    the month for monthly, and the day and month for yearly. A day past the end of a month falls
    on its last day (the 31st is paid on 28/29 February). The next due date isn't stored: it
    follows from the latest payment linked to it (links of kind "recurring", transaction →
    recurring), so deleting a transaction or undoing an import never leaves it stale.
    """

    __tablename__ = "recurring"

    id: Mapped[int] = mapped_column(primary_key=True)
    # ON DELETE CASCADE: the account (wealth) or payee going takes its recurring payments along.
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    payee_id: Mapped[int] = mapped_column(ForeignKey("payees.id", ondelete="CASCADE"), index=True)
    kind: Mapped[RecurringKind] = mapped_column(Enum(RecurringKind))
    status: Mapped[RecurringStatus] = mapped_column(Enum(RecurringStatus))
    interval: Mapped[RecurringInterval] = mapped_column(Enum(RecurringInterval))
    anchor_day: Mapped[int] = mapped_column(Integer)
    anchor_month: Mapped[int | None] = mapped_column(Integer, default=None)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))  # expected, always positive
    start_date: Mapped[date] = mapped_column(Date)  # nothing is expected before this day
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
