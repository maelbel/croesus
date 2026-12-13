from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class ValuationImport(Owned, Base):
    """One confirmed import of valuations from a spreadsheet (#174). Unlike the other imports it
    covers several accounts, listed in `account_ids`. The file itself is never stored: only the
    counts, and in `before` what undo needs to put things back
    (services/valuation_import/importer.py). An undone import stays, with `undone_at` set."""

    __tablename__ = "valuation_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    file_name: Mapped[str] = mapped_column(String(255))
    format: Mapped[str] = mapped_column(String(10))
    account_ids: Mapped[list] = mapped_column(JSON)
    added_count: Mapped[int] = mapped_column(Integer)
    changed_count: Mapped[int] = mapped_column(Integer)
    unchanged_count: Mapped[int] = mapped_column(Integer)
    skipped_count: Mapped[int] = mapped_column(Integer)
    rejected_count: Mapped[int] = mapped_column(Integer)
    # {"added_ids": [...], "changed": [{"id", "value", "note", "fully_priced"}, as they were]}
    before: Mapped[dict] = mapped_column(JSON)
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)


class ValuationSheetLayout(Owned, Base):
    """The last layout a user read a valuations spreadsheet with (schemas/valuation_import.py's
    ValuationLayout), offered again for their next file. One per user, as a file covers several
    accounts."""

    __tablename__ = "valuation_sheet_layouts"
    __table_args__ = (UniqueConstraint("user_id", name="uq_valuation_sheet_layouts_user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    settings: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
