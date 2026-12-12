from datetime import date
from decimal import Decimal

from app.core.users import User
from app.modules.wealth.models import (
    Account,
    AccountType,
    Currency,
    Liability,
    LiabilityType,
    Valuation,
)
from app.modules.wealth.services import networth
from app.modules.wealth.services.holdings import Holdings, holdings_for

OWNER_ID = 1  # created by the db_session fixture
OTHER_ID = 2


def _other_user(db):
    db.add(User(id=OTHER_ID, username="other"))
    db.flush()


def _account(db, user_id, value: str, name="Savings") -> Account:
    account = Account(user_id=user_id, name=name, type=AccountType.CHECKING, currency=Currency.EUR)
    db.add(account)
    db.flush()
    db.add(Valuation(user_id=user_id, account_id=account.id, date=date(2026, 1, 1), value=Decimal(value)))
    db.flush()
    return account


def _liability(db, user_id, remaining: str) -> Liability:
    liability = Liability(
        user_id=user_id, name="Loan", type=LiabilityType.CONSUMER_LOAN, currency=Currency.EUR,
        initial_amount=Decimal(remaining), remaining_amount=Decimal(remaining), start_date=date(2025, 1, 1),
    )
    db.add(liability)
    db.flush()
    return liability


class TestHoldingsFor:
    def test_only_the_users_own_accounts_and_liabilities(self, db_session):
        _other_user(db_session)
        mine = _account(db_session, OWNER_ID, "100")
        _account(db_session, OTHER_ID, "999")
        my_loan = _liability(db_session, OWNER_ID, "40")
        _liability(db_session, OTHER_ID, "999")

        assert holdings_for(db_session, OWNER_ID) == Holdings(OWNER_ID, (mine.id,), (my_loan.id,))

    def test_empty_for_a_user_without_data(self, db_session):
        assert holdings_for(db_session, OWNER_ID) == Holdings(OWNER_ID, (), ())


class TestNetWorthOverHoldings:
    def test_adds_up_exactly_the_given_accounts_and_liabilities(self, db_session):
        _other_user(db_session)
        counted = _account(db_session, OWNER_ID, "100", name="Counted")
        _account(db_session, OWNER_ID, "50", name="Left out")
        others = _account(db_session, OTHER_ID, "30")
        loan = _liability(db_session, OTHER_ID, "20")
        _liability(db_session, OWNER_ID, "999")

        holdings = Holdings(OWNER_ID, (counted.id, others.id), (loan.id,))
        result = networth.get_current_net_worth(db_session, holdings, reference_currency="EUR")

        assert (result["total_assets"], result["total_liabilities"], result["net_worth"]) == (
            Decimal(130), Decimal(20), Decimal(110),
        )
        history = networth.get_net_worth_history(db_session, holdings, reference_currency="EUR")
        assert [h["net_worth"] for h in history] == [Decimal(110)]
