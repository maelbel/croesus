from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.users import User
from app.modules.insights import service
from app.modules.insights.schemas import (
    CeilingRead,
    InsightsRead,
    InvestmentRead,
    InvestmentsRead,
)
from app.modules.wealth.models import AccountType

router = APIRouter(prefix="/insights", tags=["insights"])


@router.get("", response_model=InsightsRead)
def get_insights(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Contributions vs performance across investment accounts, and each tax wrapper against its
    deposit ceiling."""
    items = service.investments(db, user.id)
    value, paid_in, unconverted = service.investment_totals(db, items)
    investments = InvestmentsRead(
        currency=get_settings().reference_currency,
        value=value,
        paid_in=paid_in,
        market=value - paid_in,
        counted=sum(1 for i in items if i.paid_in is not None and i.value is not None and i.account.id not in unconverted),
        unconverted=unconverted,
        accounts=[
            InvestmentRead(
                account_id=i.account.id,
                account_name=i.account.name,
                account_type=i.account.type,
                currency=i.account.currency,
                value=i.value,
                paid_in=i.paid_in,
                market=i.value - i.paid_in if i.value is not None and i.paid_in is not None else None,
            )
            for i in items
        ],
    )
    ceilings = [
        CeilingRead(
            account_id=c.account.id,
            account_name=c.account.name,
            account_type=c.account.type,
            savings_kind=c.account.savings_kind,
            ceiling=c.ceiling,
            used=c.used,
            left=c.left,
            ratio=c.ratio.quantize(service.CENT / 100),
            basis=c.basis,
            balance=c.balance,
            opened_at=c.account.opened_at,
            five_years=service.five_years_after(c.account.opened_at) if c.account.type == AccountType.PEA else None,
        )
        for c in service.ceilings(db, user.id)
    ]
    return InsightsRead(investments=investments, ceilings=ceilings)
