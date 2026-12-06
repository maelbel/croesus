"""What the accounts app adds to Pulse (see app/platform/pulse.py)."""

from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.modules.wealth.models import Account, Asset, Valuation
from app.platform.pulse import PulseItem, PulseLevel, register_pulse_provider

APP_ID = "accounts"
STALE_AFTER = timedelta(days=45)


def _account_params(account: Account) -> dict:
    return {"account_id": account.id, "account_name": account.name, "account_type": account.type.value}


def unpriced_holdings(db: Session, user_id: int) -> list[PulseItem]:
    """Holdings with a ticker but no market price: their account is valued at cost instead."""
    rows = (
        db.query(Account, func.count(Asset.id))
        .join(Asset, Asset.account_id == Account.id)
        .filter(Account.user_id == user_id, Asset.symbol.isnot(None), Asset.symbol != "", Asset.current_price.is_(None))
        .group_by(Account.id)
        .order_by(Account.name)
        .all()
    )
    return [
        PulseItem(f"unpriced_holdings:{account.id}", "unpriced_holdings", PulseLevel.WARNING,
                  {**_account_params(account), "count": count})
        for account, count in rows
    ]


def stale_valuations(db: Session, user_id: int, on: date) -> list[PulseItem]:
    """Accounts whose latest value is more than 45 days old. Accounts never valued are left to
    onboarding."""
    rows = (
        db.query(Account, func.max(Valuation.date))
        .join(Valuation, Valuation.account_id == Account.id)
        .filter(Account.user_id == user_id)
        .group_by(Account.id)
        .order_by(Account.name)
        .all()
    )
    return [
        PulseItem(f"stale_valuation:{account.id}", "stale_valuation", PulseLevel.HINT,
                  {**_account_params(account), "last_date": last, "days": (on - last).days})
        for account, last in rows
        if on - last > STALE_AFTER
    ]


def accounts_pulse(db: Session, user_id: int, on: date) -> list[PulseItem]:
    return [*unpriced_holdings(db, user_id), *stale_valuations(db, user_id, on)]


def register_pulse() -> None:
    register_pulse_provider(APP_ID, accounts_pulse)
