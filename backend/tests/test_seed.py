"""scripts/seed.py: runs on a fresh database, gives the same data every time, leaves no stale rows
behind on a re-seed, and fills every cash flow screen."""

import pytest
from sqlalchemy import func

from app.core.database import Base, SessionLocal, engine
from app.modules.budget.models.envelope import Envelope
from app.modules.cashflow.models import Category, Import, Payee, Rule, Transaction
from app.modules.wealth.models import Account, LiabilityBalance
from app.modules.wealth.models.liability_balance import DERIVED_BALANCE_NOTE
from app.platform.links import Link
from scripts import seed as seed_script


@pytest.fixture
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def _fingerprint() -> list[tuple]:
    with SessionLocal() as db:
        accounts = {a.id: a.name for a in db.query(Account)}
        categories = {c.id: c.key for c in db.query(Category)}
        return sorted(
            (accounts[t.account_id], t.date.isoformat(), str(t.amount), t.label, categories.get(t.category_id))
            for t in db.query(Transaction)
        )


def _count(model, *criteria) -> int:
    with SessionLocal() as db:
        return db.query(func.count()).select_from(model).filter(*criteria).scalar()


def test_seed_is_reproducible_and_leaves_nothing_stale(fresh_db):
    seed_script.seed()
    first = _fingerprint()
    links_first = _count(Link)

    seed_script.seed()

    assert _fingerprint() == first
    assert _count(Link) == links_first  # nothing left over from the first run
    with SessionLocal() as db:
        account_ids = {a.id for a in db.query(Account)}
        assert {t.account_id for t in db.query(Transaction)} <= account_ids  # no orphans


def test_seed_fills_every_cash_flow_screen(fresh_db):
    seed_script.seed()

    assert _count(Transaction) > 100
    assert _count(Transaction, Transaction.category_id.isnot(None)) > 80  # rules did most of the work
    assert _count(Transaction, Transaction.category_id.is_(None)) > 0  # and left the inbox some work
    assert _count(Transaction, Transaction.payee_id.is_(None)) == 0
    assert _count(Payee) > 10
    assert _count(Rule) > 5
    assert _count(Import) == 1
    for kind in ("transfer", "contribution", "repayment", "fills_from"):
        assert _count(Link, Link.kind == kind) > 0, kind
    assert _count(LiabilityBalance, LiabilityBalance.note == DERIVED_BALANCE_NOTE) > 0
    assert _count(Envelope) == 7
