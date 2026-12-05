from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.users import User
from app.modules.dashboard.schemas.dashboard_layout import (
    CATALOG_WIDGET_TYPES,
    DashboardLayoutRead,
    DashboardLayoutUpdate,
    Widget,
)
from app.modules.dashboard.services.layout import get_or_create_layout

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/layout", response_model=DashboardLayoutRead)
def get_layout(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return get_or_create_layout(db, user)


def _dedupe_key(widget: Widget) -> str:
    """Legacy types are unique by type alone; catalog types by (type, source) —
    multiple stat tiles are fine as long as they're bound to different sources."""
    if widget.type in CATALOG_WIDGET_TYPES:
        if not widget.source:
            raise HTTPException(status_code=422, detail=f"{widget.type} widget is missing a source")
        return f"{widget.type}:{widget.source}"
    return widget.type


@router.patch("/layout", response_model=DashboardLayoutRead)
def update_layout(
    payload: DashboardLayoutUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    keys = [_dedupe_key(w) for w in payload.widgets]
    if len(keys) != len(set(keys)):
        raise HTTPException(status_code=422, detail="Duplicate widget")
    layout = get_or_create_layout(db, user)
    layout.widgets = [w.model_dump() for w in payload.widgets]
    db.flush()
    db.commit()
    db.refresh(layout)
    return layout
