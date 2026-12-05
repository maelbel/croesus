"""How the cash flow app reacts to other apps' events (see app/platform/events.py)."""

from sqlalchemy.orm import Session

from app.modules.cashflow.models import CsvLayout, Import, Rule, Transaction
from app.modules.cashflow.services.ledger import sync_ledger_valuations
from app.platform.events import ACCOUNT_DELETED, VALUATION_RECORDED, subscribe
from app.platform.links import remove_links_of_many

APP_ID = "cashflow"


def _remove_account_ledger(db: Session, *, user_id: int, account_id: int) -> None:
    """The ledger goes with its account. PostgreSQL already cascades the foreign keys; SQLite
    doesn't enforce them, so delete explicitly. Subscribed with no app, so it runs even while
    Cash flow is hidden."""
    ids = [row_id for (row_id,) in db.query(Transaction.id).filter(Transaction.account_id == account_id)]
    remove_links_of_many(db, user_id, "transaction", ids)
    db.query(Transaction).filter(Transaction.account_id == account_id).delete(synchronize_session=False)
    db.query(Import).filter(Import.account_id == account_id).delete(synchronize_session=False)
    db.query(CsvLayout).filter(CsvLayout.account_id == account_id).delete(synchronize_session=False)
    db.query(Rule).filter(Rule.account_id == account_id).delete(synchronize_session=False)


def _resync_ledger(db: Session, *, user_id: int | None, account_id: int) -> None:
    """A valuation changed, which may move the ledger's starting point."""
    sync_ledger_valuations(db, account_id)


def register_handlers() -> None:
    subscribe(ACCOUNT_DELETED, _remove_account_ledger, app_id=None)
    subscribe(VALUATION_RECORDED, _resync_ledger, app_id=APP_ID)
