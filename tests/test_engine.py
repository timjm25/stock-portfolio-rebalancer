import pytest

from rebalancer.engine import Position, RebalanceError, rebalance


def p(ticker, shares, weight, price):
    return Position(ticker=ticker, shares=shares, target_weight=weight, price=price)


def test_balanced_portfolio_needs_no_trades():
    # 50 shares @ $100 and 100 @ $50 are both $5,000 of a $10,000 book.
    df = rebalance([p("AAA", 50, 0.5, 100.0), p("BBB", 100, 0.5, 50.0)])

    assert list(df["action"]) == ["HOLD", "HOLD"]
    assert df["delta_shares"].abs().sum() == 0
    assert df.attrs["max_drift_pp"] == pytest.approx(0.0)


def test_drift_produces_offsetting_buy_and_sell():
    # AAA has run up to $7,000 of a $10,000 book against a 50% target.
    df = rebalance([p("AAA", 70, 0.5, 100.0), p("BBB", 60, 0.5, 50.0)])

    assert df.loc["AAA", "drift_pp"] == pytest.approx(20.0)
    assert df.loc["BBB", "drift_pp"] == pytest.approx(-20.0)
    assert df.loc["AAA", "action"] == "SELL"
    assert df.loc["AAA", "delta_shares"] == -20  # sell $2,000 of a $100 stock
    assert df.loc["BBB", "action"] == "BUY"
    assert df.loc["BBB", "delta_shares"] == 40  # buy $2,000 of a $50 stock
    assert df.attrs["net_trade_value"] == pytest.approx(0.0)


def test_whole_shares_truncate_toward_zero_and_never_overshoot():
    # A $333.33 gap in a $99.99 stock is 3.33 shares — take 3, not 4.
    df = rebalance([p("AAA", 0, 1.0, 99.99)], cash=333.33)

    assert df.loc["AAA", "delta_shares"] == 3
    assert df.attrs["residual_cash"] == pytest.approx(333.33 - 3 * 99.99)
    assert df.attrs["residual_cash"] >= 0  # never spend cash we do not have


def test_fractional_mode_lands_exactly_on_target():
    df = rebalance([p("AAA", 0, 1.0, 99.99)], cash=333.33, fractional=True)

    assert df.loc["AAA", "delta_shares"] == pytest.approx(333.33 / 99.99)
    assert df.attrs["residual_cash"] == pytest.approx(0.0)


def test_band_suppresses_trades_inside_the_threshold():
    # AAA sits 2pp off target: inside a 5pp band, outside a 1pp band.
    positions = [p("AAA", 52, 0.5, 100.0), p("BBB", 96, 0.5, 50.0)]

    assert list(rebalance(positions, band=5.0)["action"]) == ["HOLD", "HOLD"]
    assert rebalance(positions, band=1.0).loc["AAA", "action"] == "SELL"


def test_no_sell_mode_only_buys():
    df = rebalance([p("AAA", 70, 0.5, 100.0), p("BBB", 60, 0.5, 50.0)], cash=2000.0, allow_sell=False)

    assert df.loc["AAA", "action"] == "HOLD"  # over-weight, but we refuse to trim
    assert df.loc["BBB", "action"] == "BUY"
    assert df["delta_shares"].min() >= 0


def test_cash_contribution_is_deployed_toward_the_target():
    df = rebalance([p("AAA", 50, 0.5, 100.0), p("BBB", 100, 0.5, 50.0)], cash=1000.0)

    # $11,000 investable, so each sleeve targets $5,500 against $5,000 held.
    assert df.loc["AAA", "target_value"] == pytest.approx(5500.0)
    assert df.loc["AAA", "delta_shares"] == 5  # $500 / $100
    assert df.loc["BBB", "delta_shares"] == 10  # $500 / $50
    assert df.attrs["residual_cash"] == pytest.approx(0.0)


def test_new_position_bought_from_zero_shares():
    df = rebalance([p("AAA", 100, 0.5, 100.0), p("NEW", 0, 0.5, 25.0)], cash=0.0)

    assert df.loc["NEW", "current_weight"] == pytest.approx(0.0)
    assert df.loc["NEW", "action"] == "BUY"
    assert df.loc["AAA", "action"] == "SELL"


def test_zero_target_liquidates_the_holding():
    df = rebalance([p("OLD", 10, 0.0, 100.0), p("KEEP", 10, 1.0, 100.0)])

    assert df.loc["OLD", "action"] == "SELL"
    assert df.loc["OLD", "post_shares"] == 0


@pytest.mark.parametrize(
    "positions, message",
    [
        ([], "empty"),
        ([p("AAA", 1, 0.6, 10.0), p("BBB", 1, 0.6, 10.0)], "sum to"),
        ([p("AAA", 1, 1.0, 0.0)], "no usable price"),
        ([p("AAA", -1, 1.0, 10.0)], "negative share"),
        ([p("AAA", 1, 0.5, 10.0), p("AAA", 1, 0.5, 10.0)], "Duplicate"),
    ],
)
def test_invalid_portfolios_are_rejected(positions, message):
    with pytest.raises(RebalanceError, match=message):
        rebalance(positions)


def test_plan_never_spends_more_cash_than_it_has():
    # Regression: truncating each trade toward zero shrinks sell proceeds as well as buy
    # spend, so per-position rounding used to produce a plan that needed $211 more than
    # the account held. Buys must be filled against the real budget.
    df = rebalance(
        [
            p("VTI", 120, 0.40, 290.0),
            p("VXUS", 150, 0.20, 68.0),
            p("BND", 200, 0.20, 73.0),
            p("AAPL", 40, 0.10, 232.0),
            p("MSFT", 25, 0.10, 430.0),
        ],
        cash=5000.0,
    )

    assert df.attrs["residual_cash"] >= 0
    # Buys can only spend the contribution plus whatever the sells actually raised.
    proceeds = -df.loc[df["trade_value"] < 0, "trade_value"].sum()
    outlay = df.loc[df["trade_value"] > 0, "trade_value"].sum()
    assert outlay <= 5000.0 + proceeds + 1e-9


def test_buy_only_mode_is_capped_by_the_contribution():
    # With selling disabled there are no proceeds, so $100 of cash buys $100 of stock.
    df = rebalance(
        [p("AAA", 10, 0.5, 100.0), p("BBB", 1, 0.5, 40.0)], cash=100.0, allow_sell=False
    )

    assert df.attrs["residual_cash"] >= 0
    assert df["trade_value"].sum() <= 100.0 + 1e-9


def test_underweight_holdings_are_funded_first_when_cash_is_short():
    # $100 cannot fill both sleeves; the more under-weight one gets the money.
    df = rebalance(
        [p("RICH", 90, 0.5, 10.0), p("POOR", 10, 0.5, 10.0)], cash=100.0, allow_sell=False
    )

    assert df.loc["POOR", "delta_shares"] == 10
    assert df.loc["RICH", "delta_shares"] == 0


def test_negative_cash_is_rejected():
    with pytest.raises(RebalanceError, match="negative"):
        rebalance([p("AAA", 1, 1.0, 10.0)], cash=-100.0)
