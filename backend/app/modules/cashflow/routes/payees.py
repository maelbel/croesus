from collections import Counter, defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.users import User
from app.modules.cashflow.models import Payee, Transaction
from app.modules.cashflow.schemas.payee import (
    MonthTotal,
    PayeeDetail,
    PayeeMerge,
    PayeeRead,
    PayeeRename,
)
from app.modules.cashflow.services.allocations import CONTRIBUTION, REPAYMENT, targets
from app.modules.cashflow.services.payees import delete_payee, merge_payees
from app.modules.cashflow.services.transfers import not_spending_ids_select

router = APIRouter(prefix="/cashflow/payees", tags=["cashflow"])


def _not_transfers(user: User):
    return Transaction.id.notin_(not_spending_ids_select(user.id))


@router.get("", response_model=list[PayeeRead])
def list_payees(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Every payee with its number of transactions, net total and last date, by name."""
    stats = {
        payee_id: (count, total, last)
        for payee_id, count, total, last in db.query(
            Transaction.payee_id,
            func.count(Transaction.id),
            func.coalesce(func.sum(Transaction.amount), 0),
            func.max(Transaction.date),
        )
        .filter(Transaction.user_id == user.id, Transaction.payee_id.isnot(None), _not_transfers(user))
        .group_by(Transaction.payee_id)
    }
    payees = scoped(db, Payee, user).order_by(func.lower(Payee.name)).all()
    return [
        PayeeRead(
            id=payee.id,
            name=payee.name,
            transaction_count=stats.get(payee.id, (0, 0, None))[0],
            total=Decimal(stats.get(payee.id, (0, 0, None))[1]).quantize(Decimal("0.01")),
            last_date=stats.get(payee.id, (0, 0, None))[2],
        )
        for payee in payees
    ]


@router.get("/{payee_id}", response_model=PayeeDetail)
def get_payee(payee_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """One payee with its net total per month and its most frequent category. Its transactions
    are at GET /cashflow/transactions?payee_id=…"""
    payee = get_owned_or_404(db, Payee, payee_id, user, "Payee")
    rows = (
        db.query(Transaction.date, Transaction.amount, Transaction.category_id)
        .filter(Transaction.user_id == user.id, Transaction.payee_id == payee.id, _not_transfers(user))
        .all()
    )
    monthly: dict[str, Decimal] = defaultdict(Decimal)
    for day, amount, _ in rows:
        monthly[day.strftime("%Y-%m")] += amount
    categories = Counter(category_id for _, _, category_id in rows if category_id is not None)
    # Contributions are left out of the totals above (money moved to your own accounts), not here.
    all_ids = [row_id for (row_id,) in db.query(Transaction.id).filter(
        Transaction.user_id == user.id, Transaction.payee_id == payee.id
    )]
    return PayeeDetail(
        id=payee.id,
        name=payee.name,
        transaction_count=len(rows),
        total=sum((amount for _, amount, _ in rows), Decimal(0)).quantize(Decimal("0.01")),
        last_date=max((day for day, _, _ in rows), default=None),
        monthly=[MonthTotal(month=month, total=total) for month, total in sorted(monthly.items())],
        top_category_id=categories.most_common(1)[0][0] if categories else None,
        repaid_liability_ids=sorted(set(targets(db, user.id, REPAYMENT, all_ids).values())),
        contribution_account_ids=sorted(set(targets(db, user.id, CONTRIBUTION, all_ids).values())),
    )


@router.patch("/{payee_id}", response_model=PayeeRead)
def rename_payee(payee_id: int, payload: PayeeRename, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    payee = get_owned_or_404(db, Payee, payee_id, user, "Payee")
    payee.name = payload.name.strip()
    db.commit()
    return next(p for p in list_payees(db, user) if p.id == payee.id)


@router.post("/{payee_id}/merge", response_model=PayeeRead)
def merge_payee(payee_id: int, payload: PayeeMerge, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Fold this payee into `into_payee_id`. Returns the payee that remains."""
    if payload.into_payee_id == payee_id:
        raise HTTPException(status_code=422, detail="A payee can't be merged into itself.")
    source = get_owned_or_404(db, Payee, payee_id, user, "Payee")
    target = get_owned_or_404(db, Payee, payload.into_payee_id, user, "Payee")
    merge_payees(db, user.id, source, target)
    db.commit()
    return next(p for p in list_payees(db, user) if p.id == target.id)


@router.delete("/{payee_id}", status_code=204)
def remove_payee(payee_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Its transactions are kept, without a payee."""
    delete_payee(db, user.id, get_owned_or_404(db, Payee, payee_id, user, "Payee"))
    db.commit()
