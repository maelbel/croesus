import os
import tempfile
from collections.abc import Generator
from pathlib import Path

# Settings are read once and cached, so the test database must be configured
# before anything imports the app. A throwaway SQLite file keeps tests away
# from the developer's croesus.db and needs no running server.
_TEST_DB = Path(tempfile.mkdtemp(prefix="croesus-tests-")) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# Importing each module's models package registers its tables on Base.metadata
# before create_all, mirroring alembic/env.py.
import app.modules.auth.models
import app.modules.budget.models
import app.modules.dashboard.models
import app.modules.wealth.models  # noqa: F401
from app.core.database import Base


@pytest.fixture
def db_session() -> Generator[Session]:
    """A fresh in-memory SQLite database per test — isolated from both the
    dev SQLite file and Postgres, and from every other test."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
