"""Allocation chart: current vs target donuts, plus the drift that drives the trades."""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # No display in a CLI.

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

# Categorical slots are assigned in fixed order and never cycled, which is what keeps
# adjacent segments distinguishable under colorblind simulation.
SERIES = [
    "#2a78d6",  # blue
    "#1baf7a",  # aqua
    "#eda100",  # yellow
    "#008300",  # green
    "#4a3aa7",  # violet
    "#e34948",  # red
    "#e87ba4",  # magenta
    "#eb6834",  # orange
]
OTHER = "#8a8985"

SURFACE = "#fcfcfb"
TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#dcdbd6"

MAX_SLICES = 8


def _fold_small(series: pd.Series) -> pd.Series:
    """Past eight segments a pie stops being readable, so the tail becomes 'Other'."""
    if len(series) <= MAX_SLICES:
        return series
    ranked = series.sort_values(ascending=False)
    head = ranked.iloc[: MAX_SLICES - 1]
    return pd.concat([head, pd.Series({"Other": ranked.iloc[MAX_SLICES - 1 :].sum()})])


def _donut(ax, weights: pd.Series, title: str, colors: dict[str, str]) -> None:
    weights = weights[weights > 0]
    if weights.empty:
        ax.text(0.5, 0.5, "no holdings", ha="center", va="center", color=TEXT_SECONDARY)
        ax.axis("off")
        return

    wedges, _ = ax.pie(
        weights.values,
        colors=[colors.get(t, OTHER) for t in weights.index],
        startangle=90,
        counterclock=False,
        # A 2px surface gap between fills keeps neighbouring wedges from bleeding together.
        wedgeprops={"width": 0.42, "edgecolor": SURFACE, "linewidth": 2},
    )

    for wedge, (ticker, weight) in zip(wedges, weights.items()):
        # Direct-label the slices with room for it; the legend carries the rest, so
        # identity never rests on colour alone.
        if weight < 0.04:
            continue
        radians = math.radians((wedge.theta1 + wedge.theta2) / 2)
        # Sit the label in the middle of the ring (outer radius 1.0, width 0.42).
        radius = 0.79
        x = radius * math.cos(radians)
        y = radius * math.sin(radians)
        ax.text(
            x,
            y,
            f"{ticker}\n{weight * 100:.0f}%",
            ha="center",
            va="center",
            fontsize=8,
            color=TEXT_PRIMARY,
            linespacing=1.3,
        )

    ax.set_title(title, color=TEXT_PRIMARY, fontsize=11, pad=12)


def _drift_bars(ax, df: pd.DataFrame) -> None:
    drift = df["drift_pp"].sort_values()
    # Polarity, not identity: over-weight and under-weight are two poles, so this is
    # the one place a diverging pair belongs.
    colors = ["#2a78d6" if v < 0 else "#e34948" for v in drift.values]

    ax.barh(drift.index, drift.values, color=colors, height=0.6)
    ax.axvline(0, color=TEXT_SECONDARY, linewidth=1)

    for ticker, value in drift.items():
        offset = 0.12 if value >= 0 else -0.12
        ax.text(
            value + offset,
            ticker,
            f"{value:+.1f}",
            va="center",
            ha="left" if value >= 0 else "right",
            fontsize=8,
            color=TEXT_SECONDARY,
        )

    ax.set_title(
        "Drift from target  ·  under-weight ← → over-weight",
        color=TEXT_PRIMARY,
        fontsize=11,
        pad=12,
    )
    ax.set_xlabel("percentage points", color=TEXT_SECONDARY, fontsize=9)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_visible(False)
    span = max(abs(drift.min()), abs(drift.max()), 1.0) * 1.35
    ax.set_xlim(-span, span)


def render(df: pd.DataFrame, path: str | Path, title: str = "Portfolio allocation") -> Path:
    """Write the current-vs-target allocation chart to `path`."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    current = _fold_small(df["current_weight"])
    target = _fold_small(df["target_weight"])
    # Colour follows the entity, so a ticker keeps its hue across both donuts.
    tickers = list(dict.fromkeys(list(current.index) + list(target.index)))
    colors = {t: SERIES[i % len(SERIES)] for i, t in enumerate(t for t in tickers if t != "Other")}

    fig = plt.figure(figsize=(12, 5.6), facecolor=SURFACE)
    # Leave headroom for the title block and a footer for the legend, so the drift
    # panel's own title does not ride up into the subtitle.
    grid = fig.add_gridspec(
        1, 3, width_ratios=[1, 1, 1.15], wspace=0.35, top=0.80, bottom=0.14
    )

    ax_current = fig.add_subplot(grid[0])
    ax_target = fig.add_subplot(grid[1])
    ax_drift = fig.add_subplot(grid[2])
    for ax in (ax_current, ax_target, ax_drift):
        ax.set_facecolor(SURFACE)

    _donut(ax_current, current, "Current", colors)
    _donut(ax_target, target, "Target", colors)
    _drift_bars(ax_drift, df)

    handles = [
        plt.Line2D([], [], marker="o", linestyle="", markersize=8, color=colors.get(t, OTHER))
        for t in tickers
    ]
    fig.legend(
        handles,
        tickers,
        loc="lower center",
        ncol=min(len(tickers), 8),
        frameon=False,
        fontsize=9,
        labelcolor=TEXT_SECONDARY,
        bbox_to_anchor=(0.5, 0.01),
    )

    value = df.attrs.get("investable", 0.0)
    fig.suptitle(title, color=TEXT_PRIMARY, fontsize=14, x=0.5, y=0.96)
    fig.text(
        0.5,
        0.90,
        f"${value:,.0f} investable  ·  max drift {df.attrs.get('max_drift_pp', 0):.1f} pp",
        ha="center",
        va="center",
        color=TEXT_SECONDARY,
        fontsize=10,
    )

    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return path
