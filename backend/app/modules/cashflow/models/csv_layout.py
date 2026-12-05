from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class CsvLayout(Owned, Base):
    """The last CSV layout used to import into an account (schemas/csv.py's CsvLayout), offered
    again for that account's next file."""

    __tablename__ = "csv_layouts"
    __table_args__ = (UniqueConstraint("account_id", name="uq_csv_layouts_account_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    settings: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
