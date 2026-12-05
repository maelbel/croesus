from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class Category(Owned, Base):
    """A spending or income category, two levels deep (Food › Groceries).

    Defaults are created with a `key` (e.g. "food.groceries") that the frontend translates; `name`
    stays empty until the user renames one, and then wins over the key.
    """

    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_categories_user_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE"), default=None, index=True
    )
    key: Mapped[str | None] = mapped_column(String(64), default=None)
    name: Mapped[str | None] = mapped_column(String(100), default=None)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
