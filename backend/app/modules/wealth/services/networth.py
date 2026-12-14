import logging
from datetime import date
from decimal import Decimal

import pandas as pd
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.modules.wealth.models.liability import Liability
from app.modules.wealth.models.valuation import Valuation
from app.modules.wealth.services import fx
from app.modules.wealth.services.holdings import Holdings
from app.modules.wealth.services.liability_balances import balance_history, balance_on

logger = logging.getLogger(__name__)


def get_total_liabilities(
    db: Session, holdings: Holdings, reference_currency: str | None = None
) -> tuple[Decimal, list[int]]:
    """Returns (total, unconverted_liability_ids). A liability whose currency has no available FX
    rate (see fx.FxRateUnavailableError) is excluded from the total — never fabricated as 1:1 —
    and its id is reported so the caller can surface that the total is partial."""
    reference_currency = reference_currency or get_settings().reference_currency
    liabilities = db.query(Liability).filter(Liability.id.in_(holdings.liability_ids)).all()
    total = Decimal(0)
    unconverted: list[int] = []
    for liability in liabilities:
        try:
            total += fx.convert(db, liability.remaining_amount, liability.currency, reference_currency)
        except fx.FxRateUnavailableError:
            unconverted.append(liability.id)
    return total, unconverted


def latest_valuations(db: Session, holdings: Holdings) -> dict[int, Valuation]:
    """Each account's latest valuation (the latest entry of its latest day), by account id."""
    rows = (
        db.query(Valuation)
        .options(joinedload(Valuation.account))
        .filter(Valuation.account_id.in_(holdings.account_ids))
        .order_by(Valuation.account_id, Valuation.date.desc(), Valuation.id.desc())
        .all()
    )
    latest: dict[int, Valuation] = {}
    for valuation in rows:
        latest.setdefault(valuation.account_id, valuation)
    return latest


def get_current_net_worth(db: Session, holdings: Holdings, reference_currency: str | None = None) -> dict:
    """Latest known valuation of each account, minus total liabilities. All
    values converted into reference_currency (default: settings.reference_currency)
    from each account's/liability's own currency, using the current spot FX rate.

    An account or liability whose currency has no available FX rate (see
    fx.FxRateUnavailableError) is excluded from the totals rather than fabricated as a 1:1
    conversion, and reported in unconverted_accounts/unconverted_liabilities so the caller knows
    the figures are partial rather than silently wrong."""
    reference_currency = reference_currency or get_settings().reference_currency

    total_assets = Decimal(0)
    unconverted_accounts: list[int] = []
    for valuation in latest_valuations(db, holdings).values():
        try:
            total_assets += fx.convert(db, valuation.value, valuation.account.currency, reference_currency)
        except fx.FxRateUnavailableError:
            unconverted_accounts.append(valuation.account_id)

    total_liabilities, unconverted_liabilities = get_total_liabilities(db, holdings, reference_currency)

    return {
        "total_assets": total_assets,
        "total_liabilities": total_liabilities,
        "net_worth": total_assets - total_liabilities,
        "unconverted_accounts": unconverted_accounts,
        "unconverted_liabilities": unconverted_liabilities,
    }


def get_net_worth_history(db: Session, holdings: Holdings, reference_currency: str | None = None) -> list[dict]:
    """
    Net worth over time, built from valuation history. Each account is
    forward-filled between two known valuations to reconstruct a continuous
    curve. Each account's values are converted into reference_currency
    (default: settings.reference_currency) using the current spot FX rate,
    applied uniformly across the whole history — not the rate on each
    valuation's actual date.

    v1 limitation: each liability contributes its current remaining_amount
    (not amortized backward over time) to every historical point on or
    after its own start_date, and is excluded entirely before that date —
    still not a real balance-over-time, but no longer subtracts a loan's
    present-day balance from dates that precede the loan's existence.

    v1 limitation: a valuation or liability whose currency has no available FX rate (see
    fx.FxRateUnavailableError) is dropped from the reconstruction entirely — excluded from every
    date's total, logged as a warning — rather than fabricated as a 1:1 conversion. This history
    endpoint returns a bare list (see GET /dashboard/net-worth/history), so unlike
    get_current_net_worth there is no per-point field reporting which ones were dropped; check the
    logs if a history curve looks lower than expected during an FX outage.
    """
    reference_currency = reference_currency or get_settings().reference_currency

    # Same date+account_id can happen (manual entry + auto-sync same day) — order so
    # pivot_table's aggfunc="last" picks the highest id, matching get_current_net_worth's
    # explicit id-desc tiebreak instead of resolving non-deterministically.
    valuations = (
        db.query(Valuation)
        .options(joinedload(Valuation.account))
        .filter(Valuation.account_id.in_(holdings.account_ids))
        .order_by(Valuation.account_id, Valuation.date, Valuation.id)
        .all()
    )
    if not valuations:
        return []

    rows = []
    for v in valuations:
        try:
            value = float(fx.convert(db, v.value, v.account.currency, reference_currency))
        except fx.FxRateUnavailableError:
            logger.warning(
                "Dropping valuation %s (account %s, %s) from net worth history: no FX rate available",
                v.id, v.account_id, v.account.currency,
            )
            continue
        rows.append({"date": v.date, "account_id": v.account_id, "value": value})

    if not rows:
        return []

    df = pd.DataFrame(rows)

    pivot = df.pivot_table(
        index="date", columns="account_id", values="value", aggfunc="last"
    )
    pivot = pivot.sort_index().ffill()
    total_assets_by_date = pivot.sum(axis=1)

    # Per liability: its start date and its balance history (converted), so each history point
    # subtracts the balance in effect on that date — not today's balance projected backward — and
    # a loan only counts from the date it started. A loan without recorded balances falls back to
    # its current remaining_amount.
    liabilities = db.query(Liability).filter(Liability.id.in_(holdings.liability_ids)).all()
    histories = balance_history(db, [liability.id for liability in liabilities])
    liability_balances = []
    for liability in liabilities:
        entries = histories.get(liability.id) or [(liability.start_date or date.min, liability.remaining_amount)]
        try:
            converted = [
                (day, fx.convert(db, amount, liability.currency, reference_currency)) for day, amount in entries
            ]
        except fx.FxRateUnavailableError:
            logger.warning(
                "Dropping liability %s (%s) from net worth history: no FX rate available",
                liability.id, liability.currency,
            )
            continue
        liability_balances.append((liability.start_date, converted))

    history = []
    for d, assets in total_assets_by_date.items():
        history_date = d if isinstance(d, date) else pd.Timestamp(d).date()
        total_assets = Decimal(str(round(assets, 2)))
        total_liabilities = sum(
            (
                balance_on(entries, history_date)
                for start_date, entries in liability_balances
                if start_date is None or start_date <= history_date
            ),
            Decimal(0),
        )
        history.append(
            {
                "date": history_date.isoformat(),
                "total_assets": total_assets,
                "total_liabilities": total_liabilities,
                "net_worth": total_assets - total_liabilities,
            }
        )
    return history


def account_values_on(db: Session, holdings: Holdings, day: date, reference_currency: str | None = None) -> dict[int, Decimal]:
    """Each account's latest value on or before `day`, in reference_currency. An account with no
    value yet, or whose currency has no FX rate, is left out."""
    reference_currency = reference_currency or get_settings().reference_currency
    rows = (
        db.query(Valuation)
        .options(joinedload(Valuation.account))
        .filter(Valuation.account_id.in_(holdings.account_ids), Valuation.date <= day)
        .order_by(Valuation.account_id, Valuation.date.desc(), Valuation.id.desc())
        .all()
    )
    values: dict[int, Decimal | None] = {}
    for valuation in rows:
        if valuation.account_id in values:
            continue
        try:
            values[valuation.account_id] = fx.convert(db, valuation.value, valuation.account.currency, reference_currency)
        except fx.FxRateUnavailableError:
            values[valuation.account_id] = None  # skipped below; keeps older rows from standing in
    return {account_id: value for account_id, value in values.items() if value is not None}


def liabilities_on(db: Session, holdings: Holdings, day: date, reference_currency: str | None = None) -> Decimal:
    """What the liabilities owed on `day`, in reference_currency: their balance history when there is
    one, else their remaining amount from their start date. Unconvertible ones are left out."""
    reference_currency = reference_currency or get_settings().reference_currency
    history = balance_history(db, list(holdings.liability_ids))
    total = Decimal(0)
    for liability in db.query(Liability).filter(Liability.id.in_(holdings.liability_ids)):
        entries = history.get(liability.id)
        if entries:
            amount = balance_on(entries, day)
        elif liability.start_date is None or liability.start_date <= day:
            amount = liability.remaining_amount
        else:
            continue
        try:
            total += fx.convert(db, amount, liability.currency, reference_currency)
        except fx.FxRateUnavailableError:
            continue
    return total
