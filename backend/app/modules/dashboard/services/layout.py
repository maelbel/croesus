from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.ownership import scoped
from app.core.users import User
from app.modules.dashboard.models.dashboard_layout import DashboardLayout

# Layout a user starts with — the same composition migration 49dec532a774 gave the original
# single layout.
DEFAULT_WIDGETS = [
    {"id": "statTile:net_worth", "type": "statTile", "source": "net_worth", "x": 0, "y": 0, "w": 6, "h": 1},
    {"id": "statTile:total_debt", "type": "statTile", "source": "total_debt", "x": 6, "y": 0, "w": 6, "h": 1},
    {"id": "statTile:envelopes_remaining", "type": "statTile", "source": "envelopes_remaining", "x": 0, "y": 1, "w": 6, "h": 1},
    {"id": "statTile:emergency_fund", "type": "statTile", "source": "emergency_fund", "x": 6, "y": 1, "w": 6, "h": 1},
    {"id": "trendChart:net_worth", "type": "trendChart", "source": "net_worth", "x": 0, "y": 2, "w": 8, "h": 3},
    {"id": "breakdownDonut:assets_by_class", "type": "breakdownDonut", "source": "assets_by_class", "x": 8, "y": 2, "w": 4, "h": 3},
    {"id": "list:accounts", "type": "list", "source": "accounts", "x": 0, "y": 5, "w": 7, "h": 3},
    {"id": "payoffStatus:debt_payoff", "type": "payoffStatus", "source": "debt_payoff", "x": 7, "y": 5, "w": 5, "h": 3},
]


def get_or_create_layout(db: Session, user: User) -> DashboardLayout:
    """The user's layout, created from DEFAULT_WIDGETS on first use."""
    layout = scoped(db, DashboardLayout, user).one_or_none()
    if layout is not None:
        return layout
    layout = DashboardLayout(user_id=user.id, widgets=DEFAULT_WIDGETS)
    db.add(layout)
    try:
        db.commit()
    except IntegrityError:  # created by a concurrent request
        db.rollback()
        layout = scoped(db, DashboardLayout, user).one()
    return layout
