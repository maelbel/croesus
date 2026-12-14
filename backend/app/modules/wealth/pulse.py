"""What the accounts app adds to Pulse (see app/platform/pulse.py)."""

from datetime import date, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.modules.wealth.models import Account, Asset, Valuation
from app.platform.pulse import PulseItem, PulseLevel, register_pulse_provider

APP_ID = "accounts"
STALE_AFTER = timedelta(days=45)


def _account_params(account: Account) -> dict:
    return {"account_id": account.id, "account_name": account.name, "account_type": account.type.value}


def unpriced_holdings(db: Session, user_id: int) -> list[PulseItem]:
    """Holdings that should have a market price but have none fetched: those with a ticker the
    price job hasn't priced, and those with only an ISIN, which it can't price. Until then their
    account is valued at the price their broker file gave, or at cost."""
    rows = (
        db.query(Account, func.count(Asset.id))
        .join(Asset, Asset.account_id == Account.id)
        .filter(
            Account.user_id == user_id,
            or_(Asset.symbol.isnot(None) & (Asset.symbol != ""), Asset.isin.isnot(None)),
            Asset.price_updated_at.is_(None),
        )
        .group_by(Account.id)
        .order_by(Account.name)
        .all()
    )
    return [
        PulseItem(f"unpriced_holdings:{account.id}", "unpriced_holdings", PulseLevel.WARNING,
                  {**_account_params(account), "count": count})
        for account, count in rows
    ]


def stale_valuations(db: Session, user_id: int, on: date, after: timedelta = STALE_AFTER) -> list[PulseItem]:
    """Accounts the user owns whose latest value is more than `after` old (Pulse: 45 days; the
    stale valuation notification: the user's threshold). Accounts never valued are left to
    onboarding. Only owned accounts, never ones shared with the user: their owner keeps them up to
    date."""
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
        if on - last > after
    ]


def accounts_pulse(db: Session, user_id: int, on: date) -> list[PulseItem]:
    return [*unpriced_holdings(db, user_id), *stale_valuations(db, user_id, on)]


def register_pulse() -> None:
    register_pulse_provider(APP_ID, accounts_pulse)
