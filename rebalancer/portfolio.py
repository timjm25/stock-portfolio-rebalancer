"""Loading a portfolio definition from CSV."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .engine import Position, RebalanceError

REQUIRED_COLUMNS = {"ticker", "shares", "target_weight"}


def load_portfolio(path: str | Path) -> list[tuple[str, float, float]]:
    """Read a portfolio CSV into (ticker, shares, target_weight) triples.

    Expected columns: ticker, shares, target_weight. Weights may be written either
    as fractions (0.25) or as percentages (25) — a column summing to ~100 is read
    as percentages.
    """
    path = Path(path)
    if not path.exists():
        raise RebalanceError(f"Portfolio file not found: {path}")

    df = pd.read_csv(path)
    df.columns = [c.strip().lower() for c in df.columns]

    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise RebalanceError(
            f"{path} is missing column(s): {', '.join(sorted(missing))}. "
            f"Expected: {', '.join(sorted(REQUIRED_COLUMNS))}"
        )

    df = df[df["ticker"].notna()]
    df["ticker"] = df["ticker"].astype(str).str.strip().str.upper()
    df = df[df["ticker"] != ""]

    if df.empty:
        raise RebalanceError(f"{path} contains no holdings.")

    for column in ("shares", "target_weight"):
        df[column] = pd.to_numeric(df[column], errors="coerce")
        if df[column].isna().any():
            bad = df.loc[df[column].isna(), "ticker"].tolist()
            raise RebalanceError(f"{path}: non-numeric {column} for {', '.join(bad)}")

    total = df["target_weight"].sum()
    if total > 1.5:  # Written as percentages, not fractions.
        df["target_weight"] = df["target_weight"] / 100.0

    return [
        (row.ticker, float(row.shares), float(row.target_weight))
        for row in df.itertuples(index=False)
    ]


def build_positions(
    rows: list[tuple[str, float, float]], prices: dict[str, float]
) -> list[Position]:
    return [
        Position(ticker=ticker, shares=shares, target_weight=weight, price=prices[ticker])
        for ticker, shares, weight in rows
    ]
