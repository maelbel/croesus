"""adopt_single_owner_data keeps a single-owner instance's data visible when its auth
configuration changes, and never merges two real owners."""

from app.core.ownership import adopt_single_owner_data
from app.core.users import User
from app.modules.budget.models import Envelope
from app.modules.dashboard.models import DashboardLayout
from app.modules.wealth.models import Account, AccountType


def _user(db, username: str) -> User:
    user = User(username=username)
    db.add(user)
    db.flush()
    return user


def _data_for(db, user: User) -> None:
    db.add(Account(user_id=user.id, name=f"{user.username} checking", type=AccountType.CHECKING))
    db.add(Envelope(user_id=user.id, name=f"{user.username} groceries"))
    db.add(DashboardLayout(user_id=user.id, widgets=[]))
    db.flush()


def _owners(db, model) -> set[int]:
    return {row.user_id for row in db.query(model).all()}


def test_new_owner_takes_over_the_previous_single_owners_data(db_session):
    local = _user(db_session, "local")
    _data_for(db_session, local)
    admin = _user(db_session, "admin")

    adopt_single_owner_data(db_session, admin)

    for model in (Account, Envelope, DashboardLayout):
        assert _owners(db_session, model) == {admin.id}


def test_owner_with_data_of_their_own_adopts_nothing(db_session):
    local = _user(db_session, "local")
    _data_for(db_session, local)
    admin = _user(db_session, "admin")
    db_session.add(Envelope(user_id=admin.id, name="admin envelope"))
    db_session.flush()

    adopt_single_owner_data(db_session, admin)

    assert _owners(db_session, Account) == {local.id}


def test_never_merges_two_existing_owners(db_session):
    alice, bob = _user(db_session, "alice"), _user(db_session, "bob")
    _data_for(db_session, alice)
    _data_for(db_session, bob)
    newcomer = _user(db_session, "newcomer")

    adopt_single_owner_data(db_session, newcomer)

    assert _owners(db_session, Account) == {alice.id, bob.id}


def test_nothing_to_adopt_on_an_empty_instance(db_session):
    admin = _user(db_session, "admin")
    adopt_single_owner_data(db_session, admin)
    assert db_session.query(Account).count() == 0
