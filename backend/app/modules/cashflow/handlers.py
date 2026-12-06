"""How the cash flow app reacts to other apps' events (see app/platform/events.py)."""

from sqlalchemy.orm import Session

from app.modules.cashflow.models import CsvLayout, Import, Recurring, Rule, Transaction
from app.modules.cashflow.services.allocations import (
    resync_all_liabilities,
    resync_liability,
)
from app.modules.cashflow.services.ledger import sync_ledger_valuations
from app.modules.cashflow.services.recurring import delete_recurring_where
from app.modules.cashflow.services.splits import delete_parts_where
from app.modules.wealth.models import Liability
from app.platform.events import (
    ACCOUNT_DELETED,
    LIABILITY_BALANCE_RECORDED,
    VALUATION_RECORDED,
    subscribe,
)
from app.platform.links import remove_links_of_many

APP_ID = "cashflow"


def _remove_account_ledger(db: Session, *, user_id: int, account_id: int) -> None:
    """The ledger goes with its account. PostgreSQL already cascades the foreign keys; SQLite
    doesn't enforce them, so delete explicitly. Subscribed with no app, so it runs even while
    Cash flow is hidden."""
    ids = [row_id for (row_id,) in db.query(Transaction.id).filter(Transaction.account_id == account_id)]
    remove_links_of_many(db, user_id, "transaction", ids)
    delete_parts_where(db, user_id, Transaction.account_id == account_id)
    db.query(Transaction).filter(Transaction.account_id == account_id).delete(synchronize_session=False)
    db.query(Import).filter(Import.account_id == account_id).delete(synchronize_session=False)
    db.query(CsvLayout).filter(CsvLayout.account_id == account_id).delete(synchronize_session=False)
    db.query(Rule).filter(Rule.account_id == account_id).delete(synchronize_session=False)
    db.query(Rule).filter(Rule.contribution_account_id == account_id).delete(synchronize_session=False)
    delete_recurring_where(db, user_id, Recurring.account_id == account_id)
    # Its repayments are gone with its transactions: the loans they paid follow.
    resync_all_liabilities(db, user_id)


def _resync_ledger(db: Session, *, user_id: int | None, account_id: int) -> None:
    """A valuation changed, which may move the ledger's starting point."""
    sync_ledger_valuations(db, account_id)


def _resync_loan(db: Session, *, user_id: int, liability_id: int) -> None:
    """A manual balance changed (or the loan was deleted): rebuild its derived balances, or drop
    the rules that pointed at a loan that's gone (SQLite doesn't enforce their ON DELETE)."""
    if db.get(Liability, liability_id) is None:
        db.query(Rule).filter(Rule.repayment_liability_id == liability_id).delete(synchronize_session=False)
        return
    resync_liability(db, user_id, liability_id)


def register_handlers() -> None:
    subscribe(ACCOUNT_DELETED, _remove_account_ledger, app_id=None)
    subscribe(VALUATION_RECORDED, _resync_ledger, app_id=APP_ID)
    subscribe(LIABILITY_BALANCE_RECORDED, _resync_loan, app_id=None)
