"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys

import pandas as pd

from . import chart
from .engine import RebalanceError, rebalance
from .portfolio import build_positions, load_portfolio
from .prices import fetch_prices, parse_price_override


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rebalance",
        description="Compare a portfolio against its target allocation using live market "
        "prices, and work out the trades that close the gap.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""examples:
  rebalance -p portfolio.csv
  rebalance -p portfolio.csv --cash 5000 --no-sell
  rebalance -p portfolio.csv --band 2 --chart allocation.png
  rebalance -p portfolio.csv --price AAPL=190.50 --price MSFT=420 --json
""",
    )
    parser.add_argument(
        "-p", "--portfolio", required=True, help="CSV with ticker, shares, target_weight columns"
    )
    parser.add_argument(
        "-c", "--cash", type=float, default=0.0, help="new cash to deploy in this rebalance"
    )
    parser.add_argument(
        "-b",
        "--band",
        type=float,
        default=0.0,
        help="no-trade band in percentage points; holdings drifting less than this are left alone",
    )
    parser.add_argument(
        "--fractional", action="store_true", help="allow fractional shares (default: whole shares)"
    )
    parser.add_argument(
        "--no-sell",
        action="store_true",
        help="only buy — rebalance with new cash instead of trimming winners",
    )
    parser.add_argument("--chart", metavar="PATH", help="write the allocation chart to a PNG")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of a table")
    parser.add_argument(
        "--price",
        action="append",
        default=[],
        metavar="TICKER=PRICE",
        help="override the live price for a ticker (repeatable; also lets you run offline)",
    )
    return parser


def _format_table(df: pd.DataFrame) -> str:
    view = pd.DataFrame(
        {
            "PRICE": df["price"].map("{:,.2f}".format),
            "SHARES": df["shares"].map("{:,.4g}".format),
            "VALUE": df["current_value"].map("${:,.0f}".format),
            "CURRENT": (df["current_weight"] * 100).map("{:.1f}%".format),
            "TARGET": (df["target_weight"] * 100).map("{:.1f}%".format),
            "DRIFT": df["drift_pp"].map("{:+.1f}pp".format),
            "ACTION": df["action"],
            "SHARES Δ": df["delta_shares"].map(lambda v: "—" if v == 0 else f"{v:+,.4g}"),
            "TRADE": df["trade_value"].map(lambda v: "—" if v == 0 else f"${v:+,.0f}"),
        }
    )
    return view.to_string()


def _summary(df: pd.DataFrame) -> str:
    a = df.attrs
    trades = df[df["action"] != "HOLD"]
    lines = [
        "",
        f"Portfolio value   ${a['portfolio_value']:,.2f}",
    ]
    if a["cash_in"]:
        lines.append(f"Cash contributed  ${a['cash_in']:,.2f}")
        lines.append(f"Investable total  ${a['investable']:,.2f}")
    lines += [
        f"Max drift         {a['max_drift_pp']:.1f} pp",
        f"Trades            {len(trades)} ({(trades['action'] == 'BUY').sum()} buy, "
        f"{(trades['action'] == 'SELL').sum()} sell)",
        f"Net cash to trade ${abs(a['net_trade_value']):,.2f}"
        + ("  (net proceeds)" if a["net_trade_value"] < 0 else "  (net outlay)"),
        f"Cash left over    ${a['residual_cash']:,.2f}",
    ]
    if trades.empty:
        lines.append("\nAlready on target — nothing to do.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        overrides = dict(parse_price_override(raw) for raw in args.price)
        rows = load_portfolio(args.portfolio)
        prices = fetch_prices([ticker for ticker, _, _ in rows], overrides)
        positions = build_positions(rows, prices)
        df = rebalance(
            positions,
            cash=args.cash,
            band=args.band,
            fractional=args.fractional,
            allow_sell=not args.no_sell,
        )
    except RebalanceError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    chart_path = None
    if args.chart:
        chart_path = str(chart.render(df, args.chart))

    if args.json:
        payload = {
            "summary": {**df.attrs, "chart": chart_path},
            "positions": json.loads(df.reset_index().to_json(orient="records")),
        }
        print(json.dumps(payload, indent=2))
    else:
        print(_format_table(df))
        print(_summary(df))
        if chart_path:
            print(f"\nChart written to {chart_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
