from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.core import current_user
from app.core.security import create_access_token
from app.core.users import LOCAL_USERNAME, User


def _request(authorization: str | None = None) -> Request:
    headers = [(b"authorization", authorization.encode())] if authorization else []
    return Request({"type": "http", "headers": headers})


@pytest.fixture
def auth_enabled(monkeypatch):
    monkeypatch.setattr(current_user, "get_settings", lambda: SimpleNamespace(auth_enabled=True))


def test_auth_disabled_resolves_to_the_implicit_local_user(db_session):
    user = current_user.get_current_user(_request(), db_session)
    assert user.username == LOCAL_USERNAME
    # Same row on every request, not a new one each time.
    assert current_user.get_current_user(_request(), db_session).id == user.id


def test_auth_enabled_resolves_the_token_user(db_session, auth_enabled):
    db_session.add(User(username="admin"))
    db_session.commit()
    token = create_access_token("admin")
    assert current_user.get_current_user(_request(f"Bearer {token}"), db_session).username == "admin"


@pytest.mark.parametrize("authorization", [None, "Bearer not-a-token", "Basic abc"])
def test_auth_enabled_rejects_a_missing_or_invalid_token(db_session, auth_enabled, authorization):
    with pytest.raises(HTTPException) as exc:
        current_user.get_current_user(_request(authorization), db_session)
    assert exc.value.status_code == 401


def test_auth_enabled_rejects_a_valid_token_for_a_deleted_user(db_session, auth_enabled):
    token = create_access_token("gone")
    with pytest.raises(HTTPException) as exc:
        current_user.get_current_user(_request(f"Bearer {token}"), db_session)
    assert exc.value.status_code == 401
