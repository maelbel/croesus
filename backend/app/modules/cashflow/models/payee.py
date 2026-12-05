from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class Payee(Owned, Base):
    """Who a transaction was paid to (or received from), built from cleaned bank labels.

    `key` is the normalized name the payee was created from; `name` is what's shown and can be
    renamed freely.
    """

    __tablename__ = "payees"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_payees_user_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    key: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PayeeAlias(Owned, Base):
    """A label key that belongs to another payee since a merge, so later imports of that label
    go straight to the merged payee."""

    __tablename__ = "payee_aliases"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_payee_aliases_user_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200))
    payee_id: Mapped[int] = mapped_column(ForeignKey("payees.id", ondelete="CASCADE"), index=True)
