from datetime import datetime

from sqlalchemy import JSON, DateTime, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class DashboardLayout(Owned, Base):
    """One row per user holding their dashboard's widget layout."""

    __tablename__ = "dashboard_layouts"
    __table_args__ = (UniqueConstraint("user_id", name="uq_dashboard_layouts_user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    widgets: Mapped[list[dict]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )
