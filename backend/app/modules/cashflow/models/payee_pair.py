from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class KeptSeparatePayees(Owned, Base):
    """Two payees the user said aren't the same ("Keep separate" on a duplicate suggestion): that
    pair is never suggested again. Stored once, the smaller id first."""

    __tablename__ = "kept_separate_payees"
    __table_args__ = (UniqueConstraint("user_id", "payee_id", "other_payee_id", name="uq_kept_separate_payees"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # ON DELETE CASCADE: a payee merged or deleted takes its pairs along.
    payee_id: Mapped[int] = mapped_column(ForeignKey("payees.id", ondelete="CASCADE"), index=True)
    other_payee_id: Mapped[int] = mapped_column(ForeignKey("payees.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
