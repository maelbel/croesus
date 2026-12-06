from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class TransactionSplit(Owned, Base):
    """One part of a transaction split across categories: a bank line of €120 at a supermarket
    can be €90 of groceries and €30 of household goods. A split transaction's parts add up to its
    amount, to the cent; totals by category and envelopes count the parts, not the whole."""

    __tablename__ = "transaction_splits"

    id: Mapped[int] = mapped_column(primary_key=True)
    # ON DELETE CASCADE: a deleted transaction takes its parts along.
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"), index=True)
    # A deleted category leaves its part uncategorized, as it does a whole transaction.
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), default=None)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))  # signed, as the transaction's
