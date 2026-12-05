"""Categories: the default set, the two-level tree, and what deleting one takes with it."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.ownership import scoped
from app.core.users import User
from app.modules.cashflow.models import Category

# Default categories, created for a user the first time their categories are listed. Each key
# ("food.groceries") is translated by the frontend; renaming a category stores a name instead.
DEFAULT_CATEGORIES: dict[str, list[str]] = {
    "income": ["salary", "benefits", "refunds", "other_income"],
    "housing": ["rent", "utilities", "home_insurance", "maintenance"],
    "food": ["groceries", "restaurants"],
    "transport": ["fuel", "public_transport", "car", "parking"],
    "health": ["doctor", "pharmacy", "health_insurance"],
    "shopping": ["clothing", "electronics", "home"],
    "leisure": ["subscriptions", "sports", "travel", "culture"],
    "bills": ["phone_internet", "bank_fees", "taxes"],
    "family": ["childcare", "education"],
    "savings": ["savings_transfers", "investments"],
    "other": ["cash_withdrawal", "gifts", "misc"],
}


def ensure_default_categories(db: Session, user: User) -> None:
    """Give a user the default set if they have no category at all yet."""
    if scoped(db, Category, user).first() is not None:
        return
    for parent_position, (parent_key, children) in enumerate(DEFAULT_CATEGORIES.items()):
        parent = Category(user_id=user.id, key=parent_key, position=parent_position)
        db.add(parent)
        db.flush()
        for position, child_key in enumerate(children):
            db.add(Category(user_id=user.id, parent_id=parent.id, key=f"{parent_key}.{child_key}", position=position))
    db.flush()


def require_category(db: Session, user: User, category_id: int) -> Category:
    category = scoped(db, Category, user).filter(Category.id == category_id).first()
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")
    return category


def check_parent(db: Session, user: User, parent_id: int | None, moving: Category | None = None) -> None:
    """Categories are two levels deep: a parent must be top-level, and a category that has
    children can't become a child itself."""
    if parent_id is None:
        return
    parent = require_category(db, user, parent_id)
    if parent.parent_id is not None:
        raise HTTPException(status_code=422, detail="Categories have two levels: choose a top-level parent.")
    if moving is not None:
        if parent.id == moving.id:
            raise HTTPException(status_code=422, detail="A category can't be its own parent.")
        if scoped(db, Category, user).filter(Category.parent_id == moving.id).first() is not None:
            raise HTTPException(
                status_code=422, detail="This category has subcategories, so it has to stay at the top level."
            )


def with_children(db: Session, user_id: int, category_ids: set[int]) -> set[int]:
    """The categories plus their subcategories."""
    if not category_ids:
        return set()
    children = {
        row_id
        for (row_id,) in db.query(Category.id).filter(
            Category.user_id == user_id, Category.parent_id.in_(category_ids)
        )
    }
    return category_ids | children
