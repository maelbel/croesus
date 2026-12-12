"""Who an OIDC identity logs in as once an instance can have several users (#204)."""

from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core import household as households
from app.core import oidc
from app.core.config import get_settings
from app.core.household import HouseholdMember
from app.core.users import User
from app.modules.auth.routes.auth import oidc_user
from app.modules.wealth.models import Account, AccountType

SETTINGS = SimpleNamespace(auth_enabled=True, password_enabled=False, admin_username="")  # owner is "sso"


def _claims(sub: str, **extra) -> dict:
    return {"sub": sub, **extra}


def test_the_first_identity_becomes_the_owner_and_takes_over_existing_data(db_session):
    db_session.add(Account(user_id=1, name="Before login", type=AccountType.CHECKING))
    db_session.commit()

    user = oidc_user(db_session, SETTINGS, None, _claims("sub-alex"))

    assert user.username == "sso"
    assert user.oidc_subject == "sub-alex"
    assert db_session.query(Account).one().user_id == user.id


def test_a_bound_identity_logs_in_as_its_user(db_session):
    first = oidc_user(db_session, SETTINGS, None, _claims("sub-alex"))
    assert oidc_user(db_session, SETTINGS, None, _claims("sub-alex")).id == first.id


def test_another_identity_without_an_invite_is_refused(db_session):
    oidc_user(db_session, SETTINGS, None, _claims("sub-alex"))
    assert oidc_user(db_session, SETTINGS, None, _claims("sub-mallory")) == "not_invited"


def test_an_identity_with_an_invite_becomes_a_member(db_session):
    alex = oidc_user(db_session, SETTINGS, None, _claims("sub-alex"))
    invite = households.create_invite(db_session, alex).invite

    bea = oidc_user(db_session, SETTINGS, invite.id, _claims("sub-bea", name="Bea"))

    assert isinstance(bea, User)
    assert (bea.oidc_subject, bea.display_name) == ("sub-bea", "Bea")
    assert households.membership_of(db_session, bea.id).household_id == invite.household_id
    assert oidc_user(db_session, SETTINGS, None, _claims("sub-bea")).id == bea.id


def test_an_invite_used_or_revoked_during_the_login_is_refused(db_session):
    alex = oidc_user(db_session, SETTINGS, None, _claims("sub-alex"))
    invite = households.create_invite(db_session, alex).invite
    households.revoke_invite(db_session, alex, invite.id)

    assert oidc_user(db_session, SETTINGS, invite.id, _claims("sub-bea")) == "invite_invalid"
    assert db_session.query(User).filter(User.oidc_subject == "sub-bea").first() is None
    assert db_session.query(HouseholdMember).count() == 1


def test_an_identity_without_a_subject_is_refused(db_session):
    assert oidc_user(db_session, SETTINGS, None, {}) == "invalid_id_token"


class TestLoginWithAnInvite:
    @pytest.fixture
    def oidc_on(self, api, monkeypatch):
        settings = get_settings()
        for name, value in [("oidc_issuer", "https://idp.example"), ("oidc_client_id", "croesus"),
                            ("oidc_client_secret", "test-secret"), ("oidc_redirect_uri", "http://testserver/auth/oidc/callback")]:
            monkeypatch.setattr(settings, name, value)

        async def discovery(issuer):
            return {"authorization_endpoint": "https://idp.example/authorize"}

        monkeypatch.setattr(oidc, "get_discovery_document", discovery)
        return api

    def _login(self, api, **params):
        return api.http.get(
            "/auth/oidc/login", params={"redirect_uri": "http://localhost:5173/", **params}, follow_redirects=False
        )

    def test_an_unusable_invite_goes_back_to_the_app_as_an_error(self, oidc_on):
        response = self._login(oidc_on, invite="made-up")
        assert response.headers["location"] == "http://localhost:5173/?error=invite_invalid"

    def test_the_state_carries_the_invites_id_never_its_token(self, oidc_on):
        with oidc_on.session_factory() as db:
            alex = User(username="alex")
            db.add(alex)
            db.commit()
            created = households.create_invite(db, alex)

        response = self._login(oidc_on, invite=created.token)

        query = parse_qs(urlsplit(response.headers["location"]).query)
        assert created.token not in response.headers["location"]
        assert oidc.read_state_token(query["state"][0])["invite_id"] == created.invite.id


def test_once_a_household_exists_no_identity_is_bound_to_the_owner_without_an_invite(db_session):
    """Password and SSO both on, the owner never signed in with SSO: a member's own identity must not
    take the owner's place."""
    owner = db_session.get(User, 1)
    households.create_invite(db_session, owner)
    settings = SimpleNamespace(auth_enabled=True, password_enabled=True, admin_username="owner")

    assert oidc_user(db_session, settings, None, _claims("sub-bea")) == "not_invited"
    assert owner.oidc_subject is None
