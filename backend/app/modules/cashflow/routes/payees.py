from collections import defaultdict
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
    KeepSeparate,
    MonthTotal,
    PayeeDetail,
    PayeeDuplicate,
    PayeeMerge,
    PayeeRead,
    PayeeRef,
    PayeeRename,
)
from app.modules.cashflow.services.allocations import CONTRIBUTION, REPAYMENT, targets
from app.modules.cashflow.services.payee_overview import (
    PayeeOverview,
    find_duplicates,
    keep_separate,
    payee_overviews,
)
from app.modules.cashflow.services.payees import delete_payee, merge_payees
from app.modules.cashflow.services.recurring import today
from app.modules.cashflow.services.transfers import not_spending_ids_select

router = APIRouter(prefix="/cashflow/payees", tags=["cashflow"])


def _not_transfers(user: User):
    return Transaction.id.notin_(not_spending_ids_select(user.id))


def _read(payee: Payee, overview: PayeeOverview) -> dict:
    return {
        "id": payee.id,
        "name": payee.name,
        "transaction_count": overview.count,
        "total": overview.total,
        "last_date": overview.last_date,
        "top_category_id": overview.top_category_id,
        "six_month_total": overview.six_month_total,
        "labels": overview.shown_labels,
        "rule_id": overview.rule.id if overview.rule else None,
        "default_category_id": overview.rule.category_id if overview.rule else None,
    }


@router.get("", response_model=list[PayeeRead])
def list_payees(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Every payee with what the Payees screen shows about it, by name: its number of
    transactions, net total, last date and last six months' total (transfers between your own
    accounts left out), its main category, its bank labels, and its rule and default category."""
    overviews = payee_overviews(db, user.id, today())
    payees = scoped(db, Payee, user).order_by(func.lower(Payee.name)).all()
    return [PayeeRead(**_read(payee, overviews[payee.id])) for payee in payees]


@router.get("/duplicates", response_model=list[PayeeDuplicate])
def list_duplicates(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Payees that look like the same one ("SUPERMARCHE COIN PARIS" and "Supermarché du Coin"),
    the smaller proposed to merge into the larger. Nothing is merged here; pairs kept separate
    are left out."""
    overviews = payee_overviews(db, user.id, today())
    return [
        PayeeDuplicate(
            payee=PayeeRef(id=found.source.id, name=found.source.name),
            label=next(iter(overviews[found.source.id].shown_labels), None),
            transaction_count=found.source_count,
            into=PayeeRef(id=found.target.id, name=found.target.name),
        )
        for found in find_duplicates(db, user.id, overviews)
    ]


@router.post("/duplicates/keep-separate", status_code=204)
def keep_payees_separate(payload: KeepSeparate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """These two payees aren't the same: never suggest merging them again."""
    if payload.payee_id == payload.other_payee_id:
        raise HTTPException(status_code=422, detail="Pick two different payees.")
    get_owned_or_404(db, Payee, payload.payee_id, user, "Payee")
    get_owned_or_404(db, Payee, payload.other_payee_id, user, "Payee")
    keep_separate(db, user.id, payload.payee_id, payload.other_payee_id)
    db.commit()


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
    # Contributions are left out of the totals above (money moved to your own accounts), not here.
    all_ids = [row_id for (row_id,) in db.query(Transaction.id).filter(
        Transaction.user_id == user.id, Transaction.payee_id == payee.id
    )]
    return PayeeDetail(
        **_read(payee, payee_overviews(db, user.id, today())[payee.id]),
        monthly=[MonthTotal(month=month, total=total) for month, total in sorted(monthly.items())],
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
