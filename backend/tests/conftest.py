import os
import tempfile
from collections.abc import Generator
from pathlib import Path
from types import SimpleNamespace

# Settings are read once and cached, so they must be configured before anything imports the
# app. A throwaway SQLite file keeps tests away from the developer's croesus.db and needs no
# running server; auth is forced off whatever the developer's .env says.
_TEST_DB = Path(tempfile.mkdtemp(prefix="croesus-tests-")) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"
for _auth_var in ("ADMIN_USERNAME", "ADMIN_PASSWORD", "OIDC_ISSUER", "OIDC_CLIENT_ID"):
    os.environ[_auth_var] = ""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Importing each module's models package registers its tables on Base.metadata
# before create_all, mirroring alembic/env.py.
import app.core.household
import app.core.users
import app.modules.assistant.models
import app.modules.budget.models
import app.modules.cashflow.models
import app.modules.dashboard.models
import app.modules.insights.models
import app.modules.wealth.models
import app.platform.apps
import app.platform.desktop_notifications
import app.platform.links
import app.platform.notifications  # noqa: F401
from app.core.config import get_settings
from app.core.current_user import get_current_user
from app.core.database import Base, get_db
from app.core.rate_limit import limiter
from app.core.security import create_access_token, hash_password
from app.core.users import User
from app.main import app as fastapi_app

# Rate limits are per-process and tests make many requests in a few seconds; test_imports turns
# the limiter back on to check the import limit itself.
limiter.enabled = False


@pytest.fixture(autouse=True)
def _offline_price_history(monkeypatch):
    """Index prices are never fetched in tests: Pulse and Insights compare with a benchmark on every
    read. A test that needs prices patches them in (see test_benchmark.py)."""
    from app.modules.wealth.services import price_history

    def offline(symbol, start, end):
        raise price_history.PriceHistoryUnavailableError("offline in tests")

    monkeypatch.setattr(price_history, "fetch_daily_closes", offline)


@pytest.fixture
def db_session() -> Generator[Session]:
    """A fresh in-memory SQLite database per test — isolated from both the
    dev SQLite file and Postgres, and from every other test."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = session_factory()
    session.add(User(id=1, username="owner"))
    session.flush()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


class ApiClient:
    """A TestClient on a fresh in-memory database, acting as whichever user `act_as` names."""

    def __init__(self, session_factory: sessionmaker) -> None:
        self.session_factory = session_factory
        self.http = TestClient(fastapi_app)
        self._user: User | None = None
        fastapi_app.dependency_overrides[get_current_user] = self._current_user

    def _current_user(self) -> User:
        assert self._user is not None, "call act_as() first"
        with self.session_factory() as db:
            return db.get(User, self._user.id)

    def create_user(self, username: str) -> User:
        with self.session_factory() as db:
            user = User(username=username)
            db.add(user)
            db.commit()
            db.refresh(user)
            db.expunge(user)
            return user

    def act_as(self, user: User) -> TestClient:
        self._user = user
        return self.http


@pytest.fixture
def api() -> Generator[ApiClient]:
    # StaticPool: every session shares the one connection, so the in-memory DB persists.
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db() -> Generator[Session]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = override_get_db
    try:
        yield ApiClient(session_factory)
    finally:
        fastapi_app.dependency_overrides.clear()
        engine.dispose()


PASSWORD = "correct horse battery"


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def h(api, monkeypatch):
    """Households (#204, #205): password login on; requests carry real bearer tokens instead of the act_as override."""
    monkeypatch.setattr(get_settings(), "admin_username", "admin")
    monkeypatch.setattr(get_settings(), "admin_password", PASSWORD)
    fastapi_app.dependency_overrides.pop(get_current_user, None)
    http = api.http

    def user(username: str, display_name: str | None = None) -> SimpleNamespace:
        with api.session_factory() as db:
            row = User(username=username, password_hash=hash_password(PASSWORD), display_name=display_name)
            db.add(row)
            db.commit()
            return SimpleNamespace(id=row.id, headers=_bearer(create_access_token(username)))

    def db():
        return api.session_factory()

    return SimpleNamespace(http=http, user=user, db=db, bearer=_bearer, password=PASSWORD)
