import pytest

from rebalancer.engine import RebalanceError
from rebalancer.portfolio import load_portfolio
from rebalancer.prices import parse_price_override


def write(tmp_path, text):
    path = tmp_path / "portfolio.csv"
    path.write_text(text)
    return path


def test_loads_fractional_weights(tmp_path):
    path = write(tmp_path, "ticker,shares,target_weight\nAAPL,10,0.6\nMSFT,5,0.4\n")

    assert load_portfolio(path) == [("AAPL", 10.0, 0.6), ("MSFT", 5.0, 0.4)]


def test_percentage_weights_are_converted(tmp_path):
    path = write(tmp_path, "ticker,shares,target_weight\nAAPL,10,60\nMSFT,5,40\n")

    assert load_portfolio(path) == [("AAPL", 10.0, 0.6), ("MSFT", 5.0, 0.4)]


def test_tickers_are_normalized_and_blank_rows_dropped(tmp_path):
    path = write(tmp_path, "Ticker,Shares,Target_Weight\n aapl ,10,0.5\nmsft,5,0.5\n,,\n")

    assert load_portfolio(path) == [("AAPL", 10.0, 0.5), ("MSFT", 5.0, 0.5)]


def test_missing_column_is_reported(tmp_path):
    path = write(tmp_path, "ticker,shares\nAAPL,10\n")

    with pytest.raises(RebalanceError, match="target_weight"):
        load_portfolio(path)


def test_non_numeric_shares_are_reported(tmp_path):
    path = write(tmp_path, "ticker,shares,target_weight\nAAPL,ten,1.0\n")

    with pytest.raises(RebalanceError, match="non-numeric shares"):
        load_portfolio(path)


def test_missing_file_is_reported(tmp_path):
    with pytest.raises(RebalanceError, match="not found"):
        load_portfolio(tmp_path / "nope.csv")


def test_price_override_parsing():
    assert parse_price_override(" aapl=190.50 ") == ("AAPL", 190.5)

    with pytest.raises(RebalanceError, match="Expected TICKER=PRICE"):
        parse_price_override("AAPL")

    with pytest.raises(RebalanceError, match="not a positive number"):
        parse_price_override("AAPL=-5")
