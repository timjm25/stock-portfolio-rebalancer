# Stock Portfolio Rebalancer

A command-line portfolio rebalancer. It pulls live market prices, measures how far each
holding has drifted from your target allocation, and tells you exactly how many shares to
buy or sell to get back on track — with a chart to go with it.

![Current vs target allocation](docs/allocation.png)

```
         PRICE SHARES    VALUE CURRENT TARGET   DRIFT ACTION SHARES Δ    TRADE
ticker
VTI     369.78    120  $44,374   47.3%  40.0%  +7.3pp   SELL      -15  $-5,547
VXUS     83.78    150  $12,567   13.4%  20.0%  -6.6pp    BUY      +81  $+6,786
BND      72.50    200  $14,500   15.4%  20.0%  -4.6pp    BUY      +63  $+4,568
AAPL    317.31     40  $12,692   13.5%  10.0%  +3.5pp   SELL       -9  $-2,856
MSFT    390.99     25   $9,775   10.4%  10.0%  +0.4pp   HOLD        —        —

Portfolio value   $93,907.75
Cash contributed  $3,000.00
Investable total  $96,907.75
Max drift         7.3 pp
Trades            4 (2 buy, 2 sell)
Net cash to trade $2,951.19  (net outlay)
Cash left over    $48.81
```

## Install

```bash
git clone https://github.com/timjm25/stock-portfolio-rebalancer.git
cd stock-portfolio-rebalancer

python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

That puts a `rebalance` command on your path. You can also run it without installing, via
`python -m rebalancer`.

## Define your portfolio

A CSV with three columns — what you hold, and what you want to hold:

```csv
ticker,shares,target_weight
VTI,120,0.40
VXUS,150,0.20
BND,200,0.20
AAPL,40,0.10
MSFT,25,0.10
```

Weights can be fractions (`0.40`) or percentages (`40`) — a column that sums to about 100
is read as percentages. They must add up to 100%, and the tool refuses to run if they
don't, rather than quietly guessing what you meant.

Two things fall out of the format for free: a ticker with `0` shares is a position you're
opening, and a target of `0` is a position you're liquidating.

## Use it

```bash
# What should I do right now?
rebalance -p portfolio.csv

# I have $5k to add — put it to work.
rebalance -p portfolio.csv --cash 5000

# Rebalance with new money only. Never sell (no capital gains).
rebalance -p portfolio.csv --cash 5000 --no-sell

# Ignore drift under 2 percentage points, and draw the chart.
rebalance -p portfolio.csv --band 2 --chart allocation.png

# Machine-readable, for piping somewhere else.
rebalance -p portfolio.csv --json
```

| Flag | What it does |
|------|--------------|
| `-p, --portfolio` | Path to your portfolio CSV (required) |
| `-c, --cash` | New cash to deploy in this rebalance |
| `-b, --band` | No-trade band, in percentage points — holdings drifting less than this are left alone |
| `--fractional` | Allow fractional shares (default is whole shares only) |
| `--no-sell` | Only buy; rebalance with new cash instead of trimming winners |
| `--chart PATH` | Write the current-vs-target allocation chart to a PNG |
| `--json` | Emit JSON instead of a table |
| `--price TICKER=N` | Override the live price for a ticker; repeatable, and lets you run offline |

## How the numbers work

**Drift** is measured against the portfolio you hold today: `current weight − target
weight`, in percentage points. If VTI is 47.3% of the book against a 40% target, it has
drifted `+7.3pp` and is over-weight by that much.

**Target values** are computed against the post-contribution total, so any cash you add is
spent moving toward the target rather than sitting in a corner.

**Trades are whole shares by default**, truncated toward zero, so a plan never overshoots
into shares you can't pay for. That rounding is also why a rebalance usually leaves a few
dollars unspent — the tool reports the leftover rather than pretending it landed exactly
on target.

**Buys are filled against a real budget.** Sells are computed first, and the buys can only
spend the cash you contributed plus what those sells actually raised — funding the most
under-weight holding first when there isn't enough to go around. This matters more than it
sounds: rounding each trade independently shrinks sell *proceeds* as well as buy *spend*,
which can quietly produce a plan that needs a few hundred dollars more than the account
holds. It's the case the test suite pins down hardest.

**The no-trade band** (`--band`) is what stops small wiggles from generating a stream of
trivial trades. Inside the band, a holding is left alone.

## The chart

`--chart` writes a PNG with three panels: current allocation, target allocation, and the
drift that drives the trades. The donuts answer "what do I hold"; the drift bars answer
"how far off am I", which is the question the trades come from — a donut is bad at showing
small differences, so that comparison gets a form that isn't.

Each ticker keeps the same color across both donuts, and the palette is colorblind-safe
with direct labels on the slices, so identity never rests on color alone.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The rebalancing math in `rebalancer/engine.py` is deliberately free of network and file
I/O — it takes prices as plain numbers and returns a DataFrame, so all of it is tested
directly against hand-computed portfolios. `--price` lets you exercise the full CLI offline
with prices you control.

```
rebalancer/
  engine.py     # drift + trade math. No I/O, fully tested
  portfolio.py  # CSV loading and validation
  prices.py     # live prices via yfinance
  chart.py      # matplotlib allocation chart
  cli.py        # argument parsing and output
```

## Notes

Prices come from Yahoo Finance via [`yfinance`](https://github.com/ranaroussi/yfinance),
which is an unofficial scrape of a free endpoint: it can be delayed, rate-limited, or
briefly wrong, and it isn't something to trust blindly for a large trade. Anything it can't
price is a hard error rather than a silent zero, and `--price` is the escape hatch.

This is a calculator, not advice. It tells you what your own stated target implies; it has
no opinion on whether that target is a good one, and it doesn't know about your taxes, wash
sales, lot selection, or spreads.

## License

MIT
