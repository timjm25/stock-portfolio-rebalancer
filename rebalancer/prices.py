"""Live market prices via yfinance."""

from __future__ import annotations

import math

import yfinance as yf

from .engine import RebalanceError


def _clean(value) -> float | None:
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if price <= 0 or math.isnan(price):
        return None
    return price


def fetch_price(ticker: str) -> float:
    """Latest price for one ticker.

    Tries the quote endpoint first, then falls back to the recent daily closes —
    fast_info goes empty for some tickers and outside of market hours.
    """
    handle = yf.Ticker(ticker)

    try:
        price = _clean(handle.fast_info.get("last_price"))
        if price is not None:
            return price
    except Exception:  # noqa: BLE001 - any quote failure just means try history
        pass

    try:
        history = handle.history(period="5d")
    except Exception as exc:  # noqa: BLE001
        raise RebalanceError(f"{ticker}: price lookup failed ({exc}).") from exc

    if not history.empty:
        closes = history["Close"].dropna()
        if not closes.empty:
            price = _clean(closes.iloc[-1])
            if price is not None:
                return price

    raise RebalanceError(
        f"{ticker}: no price available. Check the symbol, or pass --price {ticker}=<value>."
    )


def fetch_prices(tickers: list[str], overrides: dict[str, float] | None = None) -> dict[str, float]:
    """Prices for every ticker. Overrides skip the network, which is what makes
    the tool usable offline and in tests."""
    overrides = overrides or {}
    prices: dict[str, float] = {}
    errors: list[str] = []

    for ticker in tickers:
        if ticker in overrides:
            prices[ticker] = overrides[ticker]
            continue
        try:
            prices[ticker] = fetch_price(ticker)
        except RebalanceError as exc:
            errors.append(str(exc))

    if errors:
        raise RebalanceError("\n".join(errors))

    return prices


def parse_price_override(raw: str) -> tuple[str, float]:
    """Parse a `--price TICKER=123.45` argument."""
    if "=" not in raw:
        raise RebalanceError(f"Bad --price value {raw!r}. Expected TICKER=PRICE, e.g. AAPL=190.50")
    ticker, _, value = raw.partition("=")
    price = _clean(value.strip())
    if price is None:
        raise RebalanceError(f"Bad --price value {raw!r}: {value!r} is not a positive number.")
    return ticker.strip().upper(), price
