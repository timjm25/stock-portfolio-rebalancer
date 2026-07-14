"""Rebalancing math. Deliberately free of network and I/O so it can be tested directly."""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

# Targets are allowed to miss 100% by this much before we reject the portfolio.
WEIGHT_TOLERANCE = 1e-3


class RebalanceError(Exception):
    """Raised when a portfolio cannot be rebalanced as specified."""


@dataclass(frozen=True)
class Position:
    ticker: str
    shares: float
    target_weight: float  # fraction of the portfolio, e.g. 0.25 for 25%
    price: float


def validate(positions: list[Position]) -> None:
    if not positions:
        raise RebalanceError("Portfolio is empty.")

    duplicates = {p.ticker for p in positions if [q.ticker for q in positions].count(p.ticker) > 1}
    if duplicates:
        raise RebalanceError(f"Duplicate tickers: {', '.join(sorted(duplicates))}")

    for p in positions:
        if p.price <= 0 or math.isnan(p.price):
            raise RebalanceError(f"{p.ticker}: no usable price ({p.price}).")
        if p.shares < 0:
            raise RebalanceError(f"{p.ticker}: negative share count ({p.shares}).")
        if p.target_weight < 0:
            raise RebalanceError(f"{p.ticker}: negative target weight ({p.target_weight}).")

    total = sum(p.target_weight for p in positions)
    if abs(total - 1.0) > WEIGHT_TOLERANCE:
        raise RebalanceError(
            f"Target weights sum to {total:.4f}, not 1.0. "
            "Fix the target_weight column so the allocation adds up to 100%."
        )


def rebalance(
    positions: list[Position],
    cash: float = 0.0,
    band: float = 0.0,
    fractional: bool = False,
    allow_sell: bool = True,
) -> pd.DataFrame:
    """Work out the trades that move `positions` back to their target weights.

    `cash` is new money to deploy alongside the rebalance. Drift is measured against
    the portfolio as it stands today, but target values are computed against the
    post-contribution total, so a contribution is spent moving toward the target.

    `band` is a no-trade threshold in percentage points: a holding whose drift is
    inside the band is left alone, which is what keeps small wiggles from generating
    a stream of trivial trades.
    """
    validate(positions)
    if cash < 0:
        raise RebalanceError(f"Cash contribution cannot be negative ({cash}).")

    current_values = {p.ticker: p.shares * p.price for p in positions}
    portfolio_value = sum(current_values.values())
    investable = portfolio_value + cash

    if investable <= 0:
        raise RebalanceError("Portfolio has no value and no cash to invest.")

    plans = []
    for p in positions:
        current_value = current_values[p.ticker]
        # Weights describe today's portfolio, so an all-cash start reads as 0% everywhere.
        current_weight = current_value / portfolio_value if portfolio_value > 0 else 0.0
        drift_pp = (current_weight - p.target_weight) * 100
        target_value = p.target_weight * investable

        plans.append(
            {
                "position": p,
                "current_value": current_value,
                "current_weight": current_weight,
                "drift_pp": drift_pp,
                "target_value": target_value,
                "delta_value": target_value - current_value,
                "in_band": band > 0 and abs(drift_pp) < band,
                "delta_shares": 0.0,
            }
        )

    def whole(shares: float) -> float:
        # Truncate toward zero: better to stop a share short of the target than to
        # overshoot it and spend cash the portfolio does not have.
        return shares if fractional else float(math.trunc(shares))

    # Sells first, because their proceeds are what fund the buys.
    for plan in plans:
        if plan["in_band"] or plan["delta_value"] >= 0 or not allow_sell:
            continue
        plan["delta_shares"] = whole(plan["delta_value"] / plan["position"].price)

    proceeds = -sum(plan["delta_shares"] * plan["position"].price for plan in plans)
    budget = cash + proceeds

    # Buys are then filled against that budget, most under-weight holding first.
    # Truncating each trade toward zero shrinks sell proceeds as well as buy spend, so
    # the naive per-position rounding can ask for more cash than the account holds.
    # Filling against a running budget is what keeps the plan actually executable.
    buys = sorted(
        (plan for plan in plans if not plan["in_band"] and plan["delta_value"] > 0),
        key=lambda plan: plan["drift_pp"],
    )
    for plan in buys:
        price = plan["position"].price
        wanted = whole(plan["delta_value"] / price)
        affordable = budget / price if fractional else float(math.floor(budget / price))
        shares = max(0.0, min(wanted, affordable))
        plan["delta_shares"] = shares
        budget -= shares * price

    rows = []
    for plan in plans:
        p = plan["position"]
        delta_shares = plan["delta_shares"]
        trade_value = delta_shares * p.price
        post_shares = p.shares + delta_shares

        rows.append(
            {
                "ticker": p.ticker,
                "price": p.price,
                "shares": p.shares,
                "current_value": plan["current_value"],
                "current_weight": plan["current_weight"],
                "target_weight": p.target_weight,
                "drift_pp": plan["drift_pp"],
                "target_value": plan["target_value"],
                "action": "BUY" if delta_shares > 0 else "SELL" if delta_shares < 0 else "HOLD",
                "delta_shares": delta_shares,
                "trade_value": trade_value,
                "post_shares": post_shares,
                "post_weight": (post_shares * p.price) / investable if investable else 0.0,
            }
        )

    df = pd.DataFrame(rows).set_index("ticker")
    # Whole-share truncation always leaves a little cash unspent; report it rather
    # than pretending the rebalance lands exactly on target.
    df.attrs["portfolio_value"] = portfolio_value
    df.attrs["cash_in"] = cash
    df.attrs["investable"] = investable
    df.attrs["net_trade_value"] = float(df["trade_value"].sum())
    df.attrs["residual_cash"] = cash - float(df["trade_value"].sum())
    df.attrs["max_drift_pp"] = float(df["drift_pp"].abs().max())
    return df
