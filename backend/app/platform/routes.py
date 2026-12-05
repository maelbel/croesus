from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.users import User
from app.platform.apps import AppManifest, app_states, set_app_enabled

router = APIRouter(prefix="/apps", tags=["apps"])


class AppRead(BaseModel):
    id: str
    name: str
    icon: str
    route: str
    order: int
    provides: list[str]
    uses: list[str]
    can_hide: bool
    enabled: bool


class AppUpdate(BaseModel):
    enabled: bool


def _read(manifest: AppManifest, enabled: bool) -> AppRead:
    return AppRead(
        id=manifest.id,
        name=manifest.name,
        icon=manifest.icon,
        route=manifest.route,
        order=manifest.order,
        provides=list(manifest.provides),
        uses=list(manifest.uses),
        can_hide=manifest.can_hide,
        enabled=enabled,
    )


@router.get("", response_model=list[AppRead])
def list_apps(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Every app in navigation order, with whether it's on for the current user."""
    return [_read(manifest, enabled) for manifest, enabled in app_states(db, user.id)]


@router.patch("/{app_id}", response_model=AppRead)
def update_app(
    app_id: str,
    payload: AppUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Show or hide an app. Hiding keeps all of its data."""
    set_app_enabled(db, user.id, app_id, payload.enabled)
    return next(_read(m, enabled) for m, enabled in app_states(db, user.id) if m.id == app_id)
