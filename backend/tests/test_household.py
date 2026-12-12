"""Household members and invite links (#204), through the API with password login on and real tokens."""

from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.core import household as households
from app.core.config import get_settings
from app.core.current_user import get_current_user
from app.core.household import Household, HouseholdInvite
from app.core.ownership import adopt_single_owner_data
from app.core.rate_limit import limiter
from app.core.security import create_access_token, hash_password
from app.core.users import User
from app.main import app as fastapi_app
from app.modules.wealth.models import Account, AccountType

PASSWORD = "correct horse battery"


@pytest.fixture
def h(api, monkeypatch):
    """Password login on; requests carry real bearer tokens instead of the act_as override."""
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

    return SimpleNamespace(http=http, user=user, db=db)


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _invite(h, member) -> str:
    response = h.http.post("/household/invites", headers=member.headers)
    assert response.status_code == 201
    return response.json()["token"]


def _join(h, token: str, username="bea", password=PASSWORD, display_name="Bea"):
    return h.http.post(
        "/household/join", json={"token": token, "username": username, "password": password, "display_name": display_name}
    )


def _household(h, member) -> dict | None:
    return h.http.get("/household", headers=member.headers).json()["household"]


class TestInvites:
    def test_no_household_until_the_first_invite(self, h):
        alex = h.user("alex", "Alex")
        assert _household(h, alex) is None

        _invite(h, alex)

        household = _household(h, alex)
        assert household["your_role"] == "owner"
        assert [(m["name"], m["role"], m["is_you"]) for m in household["members"]] == [("Alex", "owner", True)]
        assert [i["created_by"] for i in household["pending_invites"]] == ["Alex"]

    def test_the_token_is_shown_once_and_stored_hashed(self, h):
        alex = h.user("alex")
        token = _invite(h, alex)

        assert token not in str(_household(h, alex))
        with h.db() as db:
            assert db.query(HouseholdInvite).one().token_hash == households.hash_token(token)

    def test_preview_shows_who_invites_without_a_login(self, h):
        alex = h.user("alex", "Alex")
        token = _invite(h, alex)

        response = h.http.get("/household/invites/preview", params={"token": token})

        assert response.status_code == 200
        assert response.json() == {"household_name": None, "invited_by": "Alex"}

    def test_joining_creates_a_login_and_a_membership(self, h):
        alex = h.user("alex", "Alex")
        token = _invite(h, alex)

        response = _join(h, token)

        assert response.status_code == 201
        bea = SimpleNamespace(headers=_bearer(response.json()["access_token"]))
        assert [(m["name"], m["role"], m["is_you"]) for m in _household(h, bea)["members"]] == [
            ("Alex", "owner", False), ("Bea", "member", True),
        ]
        assert h.http.post("/auth/login", json={"username": "bea", "password": PASSWORD}).status_code == 200
        assert _household(h, alex)["pending_invites"] == []

    def test_an_invite_works_once(self, h):
        token = _invite(h, h.user("alex"))
        assert _join(h, token).status_code == 201

        assert _join(h, token, username="carl").status_code == 404
        assert h.http.get("/household/invites/preview", params={"token": token}).status_code == 404

    def test_a_second_redemption_of_a_token_already_found_pending_fails(self, h):
        token = _invite(h, h.user("alex"))
        with h.db() as db:
            invite = households.find_pending_invite(db, token)
            first = User(username="bea")
            db.add(first)
            db.flush()
            households.redeem_invite(db, invite, first)
            db.commit()
            second = User(username="carl")
            db.add(second)
            db.flush()
            with pytest.raises(Exception, match="no longer valid"):
                households.redeem_invite(db, invite, second)

    def test_an_expired_or_revoked_or_unknown_invite_is_not_found(self, h):
        alex = h.user("alex")
        expired, revoked = _invite(h, alex), _invite(h, alex)
        with h.db() as db:
            invite = households.find_pending_invite(db, expired)
            invite.expires_at -= households.INVITE_VALID_FOR + timedelta(seconds=1)
            db.commit()
        revoked_id = _household(h, alex)["pending_invites"][-1]["id"]
        assert h.http.delete(f"/household/invites/{revoked_id}", headers=alex.headers).status_code == 204

        for token in (expired, revoked, "made-up"):
            assert _join(h, token).status_code == 404
        assert _household(h, alex)["pending_invites"] == []

    def test_another_households_invite_cant_be_revoked(self, h):
        alex, dan = h.user("alex"), h.user("dan")
        _invite(h, alex)
        _invite(h, dan)
        alex_invite = _household(h, alex)["pending_invites"][0]["id"]

        assert h.http.delete(f"/household/invites/{alex_invite}", headers=dan.headers).status_code == 404

    def test_a_taken_username_is_a_conflict(self, h):
        h.user("bea")
        token = _invite(h, h.user("alex"))

        assert _join(h, token, username="bea").status_code == 409
        assert _join(h, token, username="admin2").status_code == 201  # the invite wasn't used up

    def test_a_short_password_is_refused(self, h):
        token = _invite(h, h.user("alex"))
        assert _join(h, token, password="short").status_code == 422

    def test_an_existing_login_can_join_once(self, h):
        alex, bea, carl = h.user("alex"), h.user("bea"), h.user("carl")
        token = _invite(h, alex)

        response = h.http.post("/household/join/existing", json={"token": token}, headers=bea.headers)
        assert response.status_code == 200
        assert [m["name"] for m in response.json()["members"]] == ["alex", "bea"]

        _invite(h, carl)  # carl now has a household of his own
        token = _invite(h, alex)
        assert h.http.post("/household/join/existing", json={"token": token}, headers=carl.headers).status_code == 409
        assert h.http.post("/household/join/existing", json={"token": token}, headers=bea.headers).status_code == 409

    def test_any_member_can_invite(self, h):
        alex = h.user("alex")
        bea = SimpleNamespace(headers=_bearer(_join(h, _invite(h, alex)).json()["access_token"]))

        _invite(h, bea)

        assert len(_household(h, alex)["pending_invites"]) == 1

    def test_only_the_owner_renames(self, h):
        alex = h.user("alex")
        bea = SimpleNamespace(headers=_bearer(_join(h, _invite(h, alex)).json()["access_token"]))

        assert h.http.patch("/household", json={"name": "Home"}, headers=bea.headers).status_code == 403
        assert h.http.patch("/household", json={"name": " Home "}, headers=alex.headers).json()["name"] == "Home"


class TestMembers:
    def _pair(self, h):
        alex = h.user("alex")
        token = _join(h, _invite(h, alex)).json()["access_token"]
        bea = SimpleNamespace(id=_household(h, alex)["members"][1]["user_id"], headers=_bearer(token))
        return alex, bea

    def test_the_owner_removes_a_member_who_keeps_their_login_and_data(self, h):
        alex, bea = self._pair(h)
        with h.db() as db:
            db.add(Account(user_id=bea.id, name="Bea's", type=AccountType.CHECKING))
            db.commit()

        assert h.http.delete(f"/household/members/{bea.id}", headers=alex.headers).status_code == 204

        assert _household(h, bea) is None
        assert [m["name"] for m in _household(h, alex)["members"]] == ["alex"]
        assert [a["name"] for a in h.http.get("/accounts", headers=bea.headers).json()] == ["Bea's"]

    def test_a_member_leaves_but_cant_remove_others(self, h):
        alex, bea = self._pair(h)

        assert h.http.delete(f"/household/members/{alex.id}", headers=bea.headers).status_code == 403
        assert h.http.delete(f"/household/members/{bea.id}", headers=bea.headers).status_code == 204
        assert _household(h, bea) is None

    def test_the_owner_leaves_last_and_the_household_is_left_empty(self, h):
        alex, bea = self._pair(h)
        _invite(h, alex)

        assert h.http.delete(f"/household/members/{alex.id}", headers=alex.headers).status_code == 409
        h.http.delete(f"/household/members/{bea.id}", headers=alex.headers)
        assert h.http.delete(f"/household/members/{alex.id}", headers=alex.headers).status_code == 204

        assert _household(h, alex) is None
        with h.db() as db:
            assert db.query(Household).count() == 1
            assert db.query(HouseholdInvite).count() == 0

    def test_someone_outside_the_household_is_not_found(self, h):
        alex, _ = self._pair(h)
        dan = h.user("dan")
        _invite(h, dan)

        assert h.http.delete(f"/household/members/{dan.id}", headers=alex.headers).status_code == 404


class TestAdoption:
    def test_never_runs_once_a_household_has_existed(self, h):
        alex = h.user("alex")
        _invite(h, alex)
        with h.db() as db:
            db.add(Account(user_id=alex.id, name="Alex's", type=AccountType.CHECKING))
            db.commit()
            admin = User(username="new-admin")
            db.add(admin)
            db.commit()

            adopt_single_owner_data(db, admin)

            assert db.query(Account).one().user_id == alex.id


def test_hidden_when_auth_is_off(api):
    client = api.act_as(api.create_user("someone"))
    assert client.get("/household").status_code == 404
    assert client.post("/household/invites").status_code == 404
    assert client.get("/household/invites/preview", params={"token": "x"}).status_code == 404


def test_preview_and_join_are_rate_limited(h, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_auth_per_minute", 2)
    limiter.reset()
    limiter.enabled = True
    try:
        statuses = [h.http.get("/household/invites/preview", params={"token": "x"}).status_code for _ in range(3)]
        joins = [_join(h, "x", username=f"u{i}").status_code for i in range(3)]
    finally:
        limiter.enabled = False
        limiter.reset()
    assert statuses == [404, 404, 429]
    assert joins == [404, 404, 429]
