from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class PositionImport(Owned, Base):
    """One confirmed broker positions import. The file itself is never stored: only the counts,
    and in `before` the holdings as they were, so undo can put them back exactly
    (services/position_import/importer.py). An undone import stays, with `undone_at` set."""

    __tablename__ = "position_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    file_name: Mapped[str] = mapped_column(String(255))
    format: Mapped[str] = mapped_column(String(10))
    added_count: Mapped[int] = mapped_column(Integer)
    changed_count: Mapped[int] = mapped_column(Integer)
    removed_count: Mapped[int] = mapped_column(Integer)
    unchanged_count: Mapped[int] = mapped_column(Integer)
    rejected_count: Mapped[int] = mapped_column(Integer)
    # {"added_ids": [...], "assets": [every holding the import changed or removed, as it was]}
    before: Mapped[dict] = mapped_column(JSON)
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)


class PositionCsvLayout(Owned, Base):
    """The last CSV layout used to import positions into an account (schemas/position_import.py's
    PositionCsvLayout), offered again for that account's next file."""

    __tablename__ = "position_csv_layouts"
    __table_args__ = (UniqueConstraint("account_id", name="uq_position_csv_layouts_account_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    settings: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
