from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.cashflow.models.settings import (
    DEFAULT_LOW_BALANCE_BUFFER,
    CashflowSettings,
)


def low_balance_buffer(db: Session, user_id: int) -> Decimal:
    settings = db.query(CashflowSettings).filter(CashflowSettings.user_id == user_id).one_or_none()
    return settings.low_balance_buffer if settings else DEFAULT_LOW_BALANCE_BUFFER


def set_low_balance_buffer(db: Session, user_id: int, buffer: Decimal) -> None:
    settings = db.query(CashflowSettings).filter(CashflowSettings.user_id == user_id).one_or_none()
    if settings is None:
        db.add(CashflowSettings(user_id=user_id, low_balance_buffer=buffer))
    else:
        settings.low_balance_buffer = buffer
    db.commit()
