"""Daily closes of a market symbol (an index, a fund, an exchange rate) from Yahoo Finance's chart
endpoint — the same unofficial, keyless one pricing.py uses for current prices.

Closes are kept in PriceHistory, so a symbol is asked for at most once a day, and then only for
the days not stored yet. When Yahoo can't be reached, the closes already stored are used as they
are; with none stored, the series is unavailable.
"""

import logging
from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

import httpx
from sqlalchemy.orm import Session

from app.modules.wealth.models.price_history import PriceHistory, PriceSeries
from app.modules.wealth.services.pricing import YAHOO_CHART_URL, YAHOO_HEADERS

logger = logging.getLogger(__name__)


class UnknownSymbolError(Exception):
    """Yahoo Finance has no such symbol."""


class PriceHistoryUnavailableError(Exception):
    """Yahoo Finance couldn't be reached, or answered with something unreadable."""


@dataclass
class Closes:
    """A symbol's daily closes, oldest first, in `currency`."""

    currency: str
    days: list[date]
    closes: list[Decimal]

    def on(self, day: date) -> Decimal | None:
        """The close on `day`, or on the last trading day before it; None before the first one."""
        i = bisect_right(self.days, day)
        return self.closes[i - 1] if i else None


def fetch_daily_closes(symbol: str, start: date, end: date) -> tuple[str, list[tuple[date, Decimal]]]:
    """Asks Yahoo for `symbol`'s daily closes from `start` to `end`, with their currency."""
    period1 = int(datetime.combine(start, time.min, UTC).timestamp())
    period2 = int(datetime.combine(end + timedelta(days=1), time.min, UTC).timestamp())
    try:
        with httpx.Client() as client:
            response = client.get(
                YAHOO_CHART_URL.format(symbol=symbol),
                params={"period1": period1, "period2": period2, "interval": "1d"},
                headers=YAHOO_HEADERS,
                timeout=15,
            )
    except httpx.HTTPError as error:
        raise PriceHistoryUnavailableError(str(error)) from error
    if response.status_code == 404:
        raise UnknownSymbolError(symbol)
    if response.status_code != 200:
        raise PriceHistoryUnavailableError(f"Yahoo answered {response.status_code} for {symbol!r}")
    try:
        result = (response.json().get("chart") or {}).get("result")
        if not result:
            raise UnknownSymbolError(symbol)
        chart = result[0]
        currency = chart["meta"].get("currency") or ""
        stamps = chart.get("timestamp") or []
        closes = ((chart.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise PriceHistoryUnavailableError(f"Unreadable answer for {symbol!r}") from error
    offset = timedelta(seconds=chart["meta"].get("gmtoffset") or 0)
    days = []
    for stamp, close in zip(stamps, closes, strict=False):
        if close is not None:
            days.append(((datetime.fromtimestamp(stamp, UTC) + offset).date(), Decimal(str(close))))
    # London quotes in pence: "GBp" (or "GBX") is a hundredth of a pound.
    if currency in ("GBp", "GBX"):
        return "GBP", [(day, close / 100) for day, close in days]
    return currency.upper(), days


def _stored(db: Session, series: PriceSeries) -> Closes:
    rows = db.query(PriceHistory).filter(PriceHistory.symbol == series.symbol).order_by(PriceHistory.date).all()
    return Closes(series.currency, [row.date for row in rows], [row.close for row in rows])


def daily_closes(db: Session, symbol: str, start: date, today: date | None = None) -> Closes:
    """`symbol`'s daily closes from `start` (or the last trading day before it) to today.

    Raises UnknownSymbolError for a symbol Yahoo doesn't know, and PriceHistoryUnavailableError
    when Yahoo can't be reached and nothing is stored yet.
    """
    today = today or datetime.now(UTC).date()
    now = datetime.now(UTC).replace(tzinfo=None)
    # A week earlier, so a contribution on a weekend or a holiday still has a close before it.
    want_from = start - timedelta(days=7)
    series = db.query(PriceSeries).filter(PriceSeries.symbol == symbol).first()
    if series is not None and series.first_date <= want_from and series.fetched_at.date() >= today:
        return _stored(db, series)

    if series is not None and series.first_date <= want_from:
        last = db.query(PriceHistory.date).filter(PriceHistory.symbol == symbol).order_by(PriceHistory.date.desc()).first()
        fetch_from = last[0] if last else want_from
    else:
        fetch_from = want_from
    try:
        currency, fetched = fetch_daily_closes(symbol, fetch_from, today)
    except PriceHistoryUnavailableError:
        if series is None:
            raise
        logger.warning("Price history refresh failed for %s; using what is stored", symbol, exc_info=True)
        return _stored(db, series)

    known = {
        row.date: row
        for row in db.query(PriceHistory).filter(PriceHistory.symbol == symbol, PriceHistory.date >= fetch_from)
    }
    for day, close in fetched:
        if day in known:
            known[day].close = close
        else:
            db.add(PriceHistory(symbol=symbol, date=day, close=close))
    if series is None:
        series = PriceSeries(symbol=symbol, currency=currency, first_date=want_from, fetched_at=now)
        db.add(series)
    else:
        series.currency = currency or series.currency
        series.first_date = min(series.first_date, want_from)
        series.fetched_at = now
    db.commit()
    return _stored(db, series)


def closes_in(db: Session, symbol: str, start: date, currency: str, today: date | None = None) -> Closes:
    """`symbol`'s daily closes converted to `currency`, day by day, with Yahoo's exchange-rate
    history (e.g. EURUSD=X, the dollars one euro buys)."""
    closes = daily_closes(db, symbol, start, today)
    if closes.currency == currency or not closes.currency:
        return closes
    rates = daily_closes(db, f"{currency}{closes.currency}=X", start, today)
    converted_days, converted = [], []
    for day, close in zip(closes.days, closes.closes, strict=True):
        rate = rates.on(day)
        if rate:
            converted_days.append(day)
            converted.append(close / rate)
    return Closes(currency, converted_days, converted)
