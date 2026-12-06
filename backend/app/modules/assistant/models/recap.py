from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class MonthlyRecap(Owned, Base):
    """A month in a few sentences, written by the model from figures Croesus computed (kept
    alongside, so the text can be checked against them). Written again on request."""

    __tablename__ = "assistant_recaps"
    __table_args__ = (UniqueConstraint("user_id", "month", name="uq_assistant_recaps_user_month"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    month: Mapped[date] = mapped_column(Date)  # its first day
    text: Mapped[str] = mapped_column(Text)
    figures: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
