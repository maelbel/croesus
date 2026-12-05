"""Fetches current market prices for assets from free, keyless external APIs.

Stocks/ETFs/funds: Yahoo Finance's unofficial chart endpoint. Crypto:
CoinGecko's public simple-price endpoint. Both are used without an API key
by design (see ROADMAP.md) — no signup required to get this working, at the
cost of Yahoo's endpoint being unofficial/undocumented and CoinGecko only
covering the handful of coins in COINGECKO_IDS below.

A local PriceCache row per (source, symbol) means two assets sharing a
symbol only ever trigger one external call, and a refresh that follows
closely after another (scheduled + manual, or two manual clicks) reuses
the still-fresh price instead of hitting the API again — see
PRICE_CACHE_TTL_MINUTES.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.wealth.models.asset import Asset, AssetClass
from app.modules.wealth.models.price_cache import PriceCache
from app.modules.wealth.services.holdings_valuation import (
    sync_all_account_valuations_from_holdings,
)
from app.platform.events import PRICES_REFRESHED, publish

logger = logging.getLogger(__name__)

SOURCE_YAHOO = "yahoo"
SOURCE_COINGECKO = "coingecko"

YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
# A bare User-Agent isn't enough — Yahoo's unofficial endpoint 429s requests
# that don't otherwise look like they came from a browser tab on
# finance.yahoo.com (Accept/Referer/Origin included).
YAHOO_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://finance.yahoo.com/",
    "Origin": "https://finance.yahoo.com",
}

COINGECKO_PRICE_URL = "https://api.coingecko.com/api/v3/simple/price"

# CoinGecko prices by coin id, not ticker symbol — this maps the common
# ones. Add more pairs here as needed; an unmapped symbol is skipped (see
# refresh_all_asset_prices) rather than failing the whole refresh.
COINGECKO_IDS: dict[str, str] = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "USDT": "tether",
    "USDC": "usd-coin",
    "BNB": "binancecoin",
    "SOL": "solana",
    "XRP": "ripple",
    "ADA": "cardano",
    "DOGE": "dogecoin",
    "LTC": "litecoin",
    "DOT": "polkadot",
    "MATIC": "matic-network",
    "AVAX": "avalanche-2",
    "LINK": "chainlink",
    "ATOM": "cosmos",
    "XLM": "stellar",
    "TRX": "tron",
    "SHIB": "shiba-inu",
}


@dataclass
class PriceRefreshResult:
    updated: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    skipped_no_symbol: int = 0


def fetch_stock_price(client: httpx.Client, symbol: str) -> Decimal | None:
    response = client.get(YAHOO_CHART_URL.format(symbol=symbol), headers=YAHOO_HEADERS, timeout=10)
    response.raise_for_status()
    result = response.json()["chart"]["result"]
    if not result:
        return None
    price = result[0]["meta"].get("regularMarketPrice")
    return Decimal(str(price)) if price is not None else None


def fetch_crypto_prices(client: httpx.Client, symbols: list[str]) -> dict[str, Decimal]:
    ids_by_symbol = {s: COINGECKO_IDS[s] for s in symbols if s in COINGECKO_IDS}
    if not ids_by_symbol:
        return {}

    response = client.get(
        COINGECKO_PRICE_URL,
        params={"ids": ",".join(ids_by_symbol.values()), "vs_currencies": "usd"},
        timeout=10,
    )
    response.raise_for_status()
    body = response.json()

    prices: dict[str, Decimal] = {}
    for symbol, coin_id in ids_by_symbol.items():
        usd = body.get(coin_id, {}).get("usd")
        if usd is not None:
            prices[symbol] = Decimal(str(usd))
    return prices


def _cache_lookup(db: Session, source: str, symbol: str, ttl_minutes: int, now: datetime) -> Decimal | None:
    entry = db.query(PriceCache).filter(PriceCache.source == source, PriceCache.symbol == symbol).first()
    if entry is None or now - entry.fetched_at > timedelta(minutes=ttl_minutes):
        return None
    return entry.price


def _cache_store(db: Session, source: str, symbol: str, price: Decimal, now: datetime) -> None:
    entry = db.query(PriceCache).filter(PriceCache.source == source, PriceCache.symbol == symbol).first()
    if entry is not None:
        entry.price = price
        entry.fetched_at = now
    else:
        db.add(PriceCache(source=source, symbol=symbol, price=price, fetched_at=now))


def refresh_all_asset_prices(
    db: Session, cache_ttl_minutes: int | None = None, user_id: int | None = None
) -> PriceRefreshResult:
    """Refreshes every priceable asset's current_price — only `user_id`'s assets when given
    (the manual refresh route), every owner's otherwise (the background job). Never raises — a single
    bad/unknown symbol is recorded in the result and skipped, not fatal to the
    rest of the batch. Consults/populates PriceCache first, so a symbol
    fetched within cache_ttl_minutes (default: settings.price_cache_ttl_minutes)
    doesn't trigger another external call."""
    result = PriceRefreshResult()
    query = db.query(Asset)
    if user_id is not None:
        query = query.filter(Asset.user_id == user_id)
    assets = query.all()
    now = datetime.now(UTC).replace(tzinfo=None)
    ttl = cache_ttl_minutes if cache_ttl_minutes is not None else get_settings().price_cache_ttl_minutes

    priced: dict[tuple[str, str], Decimal] = {}

    with httpx.Client() as client:
        crypto_symbols = {a.symbol for a in assets if a.asset_class == AssetClass.CRYPTO and a.symbol}
        crypto_to_fetch = []
        for symbol in crypto_symbols:
            cached = _cache_lookup(db, SOURCE_COINGECKO, symbol, ttl, now)
            if cached is not None:
                priced[(SOURCE_COINGECKO, symbol)] = cached
            else:
                crypto_to_fetch.append(symbol)

        if crypto_to_fetch:
            try:
                fetched = fetch_crypto_prices(client, crypto_to_fetch)
            except Exception:
                logger.warning("Crypto price batch fetch failed", exc_info=True)
                fetched = {}
            for symbol in crypto_to_fetch:
                price = fetched.get(symbol)
                if price is not None:
                    priced[(SOURCE_COINGECKO, symbol)] = price
                    _cache_store(db, SOURCE_COINGECKO, symbol, price, now)

        stock_symbols = {a.symbol for a in assets if a.asset_class != AssetClass.CRYPTO and a.symbol}
        for symbol in stock_symbols:
            cached = _cache_lookup(db, SOURCE_YAHOO, symbol, ttl, now)
            if cached is not None:
                priced[(SOURCE_YAHOO, symbol)] = cached
                continue

            try:
                price = fetch_stock_price(client, symbol)
                if price is None:
                    raise ValueError(f"Yahoo Finance returned no price for symbol {symbol!r}")
            except Exception:
                logger.warning("Price refresh failed for symbol %s", symbol, exc_info=True)
                continue

            priced[(SOURCE_YAHOO, symbol)] = price
            _cache_store(db, SOURCE_YAHOO, symbol, price, now)

    for asset in assets:
        if not asset.symbol:
            result.skipped_no_symbol += 1
            continue

        source = SOURCE_COINGECKO if asset.asset_class == AssetClass.CRYPTO else SOURCE_YAHOO
        price = priced.get((source, asset.symbol))
        if price is None:
            result.failed.append(asset.symbol)
            continue

        asset.current_price = price
        asset.price_updated_at = now
        result.updated.append(asset.symbol)

    sync_all_account_valuations_from_holdings(db, user_id)
    publish(db, PRICES_REFRESHED, user_id=user_id)
    db.commit()
    return result
