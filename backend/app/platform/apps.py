"""App manifests and per-user app visibility.

Each module declares the apps it contributes (a manifest.py with a MANIFESTS list); main.py
registers them at startup. The frontend builds its navigation from GET /apps, and a user can hide
the apps whose manifest allows it. Hiding never deletes data: the app's routes keep working, its
page and dashboard widgets disappear, and its event handlers stop running for that user.
"""

from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import Boolean, String, UniqueConstraint
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


@dataclass(frozen=True)
class AppManifest:
    id: str
    name: str
    icon: str
    route: str
    order: int
    provides: tuple[str, ...] = field(default_factory=tuple)
    uses: tuple[str, ...] = field(default_factory=tuple)
    default_enabled: bool = True
    can_hide: bool = True


class AppPreference(Owned, Base):
    """A user's on/off choice for one app. No row means the manifest's default_enabled."""

    __tablename__ = "app_preferences"
    __table_args__ = (UniqueConstraint("user_id", "app_id", name="uq_app_preferences_user_app"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    app_id: Mapped[str] = mapped_column(String(50))
    enabled: Mapped[bool] = mapped_column(Boolean)


_registry: dict[str, AppManifest] = {}


def register_apps(*manifests: AppManifest) -> None:
    for manifest in manifests:
        if manifest.id in _registry and _registry[manifest.id] != manifest:
            raise ValueError(f"App id {manifest.id!r} is already registered")
        _registry[manifest.id] = manifest


def registered_apps() -> list[AppManifest]:
    return sorted(_registry.values(), key=lambda m: (m.order, m.id))


def _preferences(db: Session, user_id: int) -> dict[str, bool]:
    rows = db.query(AppPreference).filter(AppPreference.user_id == user_id).all()
    return {row.app_id: row.enabled for row in rows}


def _is_enabled(manifest: AppManifest, preferences: dict[str, bool]) -> bool:
    if not manifest.can_hide:
        return True
    return preferences.get(manifest.id, manifest.default_enabled)


def app_states(db: Session, user_id: int) -> list[tuple[AppManifest, bool]]:
    """Every registered app, in navigation order, with whether it's on for this user."""
    preferences = _preferences(db, user_id)
    return [(manifest, _is_enabled(manifest, preferences)) for manifest in registered_apps()]


def disabled_app_ids(db: Session, user_id: int) -> set[str]:
    return {manifest.id for manifest, enabled in app_states(db, user_id) if not enabled}


def set_app_enabled(db: Session, user_id: int, app_id: str, enabled: bool) -> None:
    manifest = _registry.get(app_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="App not found")
    if not manifest.can_hide and not enabled:
        raise HTTPException(status_code=422, detail=f"{manifest.name} can't be hidden")

    preference = (
        db.query(AppPreference)
        .filter(AppPreference.user_id == user_id, AppPreference.app_id == app_id)
        .one_or_none()
    )
    if preference is None:
        db.add(AppPreference(user_id=user_id, app_id=app_id, enabled=enabled))
    else:
        preference.enabled = enabled
    db.commit()
