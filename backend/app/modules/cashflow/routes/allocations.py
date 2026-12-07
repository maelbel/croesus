from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.users import User
from app.modules.cashflow.models import Transaction
from app.modules.cashflow.schemas.transaction import TransactionRead
from app.modules.cashflow.services.allocations import (
    CONTRIBUTION,
    REPAYMENT,
    repayment_suggestions,
    require_investment_account,
    require_liability,
    set_contribution,
    set_repayment,
)
from app.modules.cashflow.services.transfers import annotate
from app.platform.links import Link, LinkOrigin

router = APIRouter(prefix="/cashflow", tags=["cashflow"])


class ContributionSet(BaseModel):
    account_id: int


class RepaymentSet(BaseModel):
    liability_id: int


class LinkedTransactions(BaseModel):
    """Transactions linked to an account (contributions) or a loan (repayments), newest first,
    with the total paid in."""

    transactions: list[TransactionRead]
    total: Decimal
    origins: dict[int, LinkOrigin] = Field(
        default_factory=dict,
        description="How each transaction (by id) was linked: by a rule, by Croesus, or by you",
    )


def _linked(db: Session, user: User, kind: str, target_type: str, target_id: int) -> LinkedTransactions:
    origins = dict(
        db.query(Link.source_id, Link.origin).filter(
            Link.user_id == user.id, Link.kind == kind, Link.target_type == target_type, Link.target_id == target_id
        )
    )
    ids = list(origins)
    rows = (
        scoped(db, Transaction, user)
        .filter(Transaction.id.in_(ids))
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .all()
    )
    return LinkedTransactions(
        transactions=annotate(db, user.id, rows),
        total=sum((-t.amount for t in rows), Decimal(0)).quantize(Decimal("0.01")),
        origins={t.id: origins[t.id] for t in rows},
    )


@router.post("/transactions/{transaction_id}/contribution", response_model=TransactionRead)
def mark_contribution(
    transaction_id: int, payload: ContributionSet, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """This debit paid into one of your investment accounts (PEA, life insurance…): it's a
    contribution, never spending."""
    transaction = get_owned_or_404(db, Transaction, transaction_id, user, "Transaction")
    set_contribution(db, user, transaction, payload.account_id)
    db.commit()
    return annotate(db, user.id, [transaction])[0]


@router.delete("/transactions/{transaction_id}/contribution", status_code=204)
def unmark_contribution(transaction_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    set_contribution(db, user, get_owned_or_404(db, Transaction, transaction_id, user, "Transaction"), None)
    db.commit()


@router.post("/transactions/{transaction_id}/repayment", response_model=TransactionRead)
def mark_repayment(
    transaction_id: int, payload: RepaymentSet, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """This debit repaid a loan: the loan's balance is recomputed from its repayments."""
    transaction = get_owned_or_404(db, Transaction, transaction_id, user, "Transaction")
    set_repayment(db, user, transaction, payload.liability_id)
    db.commit()
    return annotate(db, user.id, [transaction])[0]


@router.delete("/transactions/{transaction_id}/repayment", status_code=204)
def unmark_repayment(transaction_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    set_repayment(db, user, get_owned_or_404(db, Transaction, transaction_id, user, "Transaction"), None)
    db.commit()


@router.get("/accounts/{account_id}/contributions", response_model=LinkedTransactions)
def account_contributions(account_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """What was paid into this investment account, apart from what it's worth."""
    require_investment_account(db, user, account_id)
    return _linked(db, user, CONTRIBUTION, "account", account_id)


@router.get("/liabilities/{liability_id}/repayments", response_model=LinkedTransactions)
def liability_repayments(liability_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_liability(db, user, liability_id)
    return _linked(db, user, REPAYMENT, "liability", liability_id)


@router.get("/liabilities/{liability_id}/repayment-suggestions", response_model=list[TransactionRead])
def liability_repayment_suggestions(
    liability_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """Debits of about the loan's monthly payment that could be its repayments, to confirm."""
    liability = require_liability(db, user, liability_id)
    return annotate(db, user.id, repayment_suggestions(db, user, liability))

