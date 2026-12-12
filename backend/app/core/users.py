from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.config import Settings
from app.core.database import Base

# Owner of every row when auth is disabled (desktop app, or a self-hosted instance without login).
LOCAL_USERNAME = "local"
# Owner when only OIDC is configured and ADMIN_USERNAME is empty.
SSO_ONLY_USERNAME = "sso"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # The OIDC `sub` this user logs in with; null until their first OIDC login.
    oidc_subject: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True, default=None)
    # Shown to the other members of their household; the username when unset.
    display_name: Mapped[str | None] = mapped_column(String(100), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


def configured_owner_username(settings: Settings) -> str:
    """The username this instance's data belongs to under the current auth configuration."""
    if not settings.auth_enabled:
        return LOCAL_USERNAME
    if settings.password_enabled:
        return settings.admin_username
    return settings.admin_username or SSO_ONLY_USERNAME


def shown_name(user: User) -> str:
    return user.display_name or user.username


def get_user(db: Session, username: str) -> User | None:
    return db.query(User).filter(User.username == username).first()


def get_or_create_user(db: Session, username: str) -> User:
    """Returns the user, creating a password-less row if missing. Safe against a concurrent
    request creating the same username first."""
    user = get_user(db, username)
    if user is not None:
        return user
    user = User(username=username, password_hash=None)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        user = get_user(db, username)
        if user is None:
            raise
    return user
