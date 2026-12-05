"""Where a debit went, beyond spending: a contribution to an investment account, or a repayment
of a loan. Both are links from the transaction (kinds "contribution" and "repayment").

- A contribution moves money into one of your own investment accounts (PEA, life insurance…),
  which has no ledger to pair with. It isn't spending; the account lists and sums it.
- A repayment pays a loan. Part of it is interest, so it stays spending in its category, but it
  also lowers the loan's balance: the loan's derived balance history is rebuilt from its
  repayments (see wealth's liability_balances).
"""

from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select, union
from sqlalchemy.orm import Session

from app.core.ownership import scoped
from app.core.users import User
from app.modules.cashflow.models import Transaction
from app.modules.cashflow.services.ledger import CASH_ACCOUNT_TYPES
from app.modules.cashflow.services.transfers import TRANSFER, paired_ids
from app.modules.wealth.models import Account, Liability
from app.modules.wealth.services.liability_balances import (
    sync_liability_balances,
    today,
)
from app.platform.links import Link, LinkOrigin, add_link

CONTRIBUTION = "contribution"
REPAYMENT = "repayment"
SUGGESTION_WINDOW = timedelta(days=400)
SUGGESTION_TOLERANCE = Decimal("0.01")  # ±1 % of the monthly payment


def _links(db: Session, user_id: int, kind: str):
    return db.query(Link).filter(Link.user_id == user_id, Link.kind == kind, Link.source_type == "transaction")


def targets(db: Session, user_id: int, kind: str, transaction_ids: list[int]) -> dict[int, int]:
    """transaction id -> the account (contribution) or liability (repayment) it's linked to."""
    if not transaction_ids:
        return {}
    return {
        link.source_id: link.target_id
        for link in _links(db, user_id, kind).filter(Link.source_id.in_(transaction_ids))
    }


def _require_debit(transaction: Transaction) -> None:
    if transaction.amount >= 0:
        raise HTTPException(status_code=422, detail="Only money going out can be a contribution or a repayment.")


def require_investment_account(db: Session, user: User, account_id: int) -> Account:
    account = scoped(db, Account, user).filter(Account.id == account_id).first()
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if account.type in CASH_ACCOUNT_TYPES:
        raise HTTPException(
            status_code=422,
            detail="Contributions go to investment accounts; money moved between cash accounts is a transfer.",
        )
    return account


def require_liability(db: Session, user: User, liability_id: int) -> Liability:
    liability = scoped(db, Liability, user).filter(Liability.id == liability_id).first()
    if liability is None:
        raise HTTPException(status_code=404, detail="Liability not found")
    return liability


def set_contribution(
    db: Session, user: User, transaction: Transaction, account_id: int | None, origin: LinkOrigin = LinkOrigin.USER
) -> None:
    """Make the debit a contribution to `account_id`, or (None) not a contribution any more."""
    if account_id is not None:
        _require_debit(transaction)
        require_investment_account(db, user, account_id)
        if transaction.id in paired_ids(db, user.id, [transaction.id]):
            raise HTTPException(status_code=409, detail="This transaction is already a transfer.")
    _links(db, user.id, CONTRIBUTION).filter(Link.source_id == transaction.id).delete(synchronize_session=False)
    if account_id is not None:
        add_link(db, user.id, ("transaction", transaction.id), ("account", account_id), CONTRIBUTION, origin)
    db.flush()


def repayments_of(db: Session, user_id: int, liability_id: int) -> list[tuple]:
    """(date, amount paid) of each repayment of the loan."""
    rows = (
        db.query(Transaction.date, Transaction.amount)
        .join(Link, (Link.source_id == Transaction.id) & (Link.source_type == "transaction"))
        .filter(Link.user_id == user_id, Link.kind == REPAYMENT, Link.target_id == liability_id)
    )
    return [(day, -amount) for day, amount in rows]


def resync_liability(db: Session, user_id: int, liability_id: int) -> None:
    liability = db.get(Liability, liability_id)
    if liability is not None and liability.user_id == user_id:
        sync_liability_balances(db, liability, repayments_of(db, user_id, liability_id))


def resync_all_liabilities(db: Session, user_id: int) -> None:
    """After transactions disappeared (deleted, undone import), without knowing which loans."""
    for (liability_id,) in db.query(Liability.id).filter(Liability.user_id == user_id):
        resync_liability(db, user_id, liability_id)


def set_repayment(
    db: Session, user: User, transaction: Transaction, liability_id: int | None, origin: LinkOrigin = LinkOrigin.USER
) -> None:
    """Make the debit a repayment of `liability_id`, or (None) not a repayment any more; the
    loans involved get their balances recomputed."""
    if liability_id is not None:
        _require_debit(transaction)
        require_liability(db, user, liability_id)
    previous = targets(db, user.id, REPAYMENT, [transaction.id]).get(transaction.id)
    _links(db, user.id, REPAYMENT).filter(Link.source_id == transaction.id).delete(synchronize_session=False)
    if liability_id is not None:
        add_link(db, user.id, ("transaction", transaction.id), ("liability", liability_id), REPAYMENT, origin)
    db.flush()
    for affected in {previous, liability_id} - {None}:
        resync_liability(db, user.id, affected)


def repayment_suggestions(db: Session, user: User, liability: Liability) -> list[Transaction]:
    """Debits of about the loan's monthly payment (±1 %) from the last ~13 months that aren't a
    repayment, transfer or contribution yet, newest first. Nothing is linked without a click."""
    if not liability.monthly_payment:
        return []
    payment = liability.monthly_payment
    # One flat UNION (SQLite rejects nested ones inside NOT IN).
    taken = union(
        select(Link.source_id).where(
            Link.user_id == user.id, Link.kind.in_([REPAYMENT, CONTRIBUTION, TRANSFER]), Link.source_type == "transaction"
        ),
        select(Link.target_id).where(Link.user_id == user.id, Link.kind == TRANSFER, Link.target_type == "transaction"),
    )
    return (
        scoped(db, Transaction, user)
        .filter(
            Transaction.amount <= -(payment * (1 - SUGGESTION_TOLERANCE)),
            Transaction.amount >= -(payment * (1 + SUGGESTION_TOLERANCE)),
            Transaction.date >= today() - SUGGESTION_WINDOW,
            Transaction.id.notin_(taken),
        )
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .limit(50)
        .all()
    )
