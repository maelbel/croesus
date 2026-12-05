import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.core.database import Base
from app.core.ownership import Owned
from app.modules.cashflow.services.labels import clean_label


class CategorySource(str, enum.Enum):
    MANUAL = "manual"
    RULE = "rule"


class Transaction(Owned, Base):
    """One movement on a cash account, imported from a bank file or entered by hand.

    `dedup_key` identifies an imported row across imports (the bank's FITID, or a hash), so
    re-importing an overlapping file adds nothing. Manual entries have none.
    """

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("account_id", "dedup_key", name="uq_transactions_account_dedup_key"),
        Index("ix_transactions_account_date", "account_id", "date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # ON DELETE CASCADE: deleting an account (wealth module) must not be blocked by its ledger.
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))  # signed, in the account's currency
    label: Mapped[str] = mapped_column(String(500))  # the bank's raw text
    label_clean: Mapped[str] = mapped_column(String(500))
    note: Mapped[str | None] = mapped_column(Text, default=None)
    import_id: Mapped[int | None] = mapped_column(ForeignKey("imports.id", ondelete="SET NULL"), default=None)
    dedup_key: Mapped[str | None] = mapped_column(String(128), default=None)
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), default=None, index=True
    )
    payee_id: Mapped[int | None] = mapped_column(
        ForeignKey("payees.id", ondelete="SET NULL"), default=None, index=True
    )
    # Who set the category: a rule may change its own choice, never a manual one.
    category_source: Mapped[CategorySource | None] = mapped_column(Enum(CategorySource), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    @validates("label")
    def _keep_clean_label_in_sync(self, _key: str, label: str) -> str:
        self.label_clean = clean_label(label)
        return label
