import pandas as pd
from scripts.stock_indicators import calculate


def test_stock_indicators_use_observed_sessions_and_keep_short_history_unavailable():
    dates = pd.bdate_range("2026-01-01", periods=22)
    rows = []
    for i, day in enumerate(dates):
        rows.append({"DATE": day, "SYMBOL": "AAA", "SERIES": "EQ",
                     "CLOSE": 100 + i, "VOLUME": 1000 + i * 10})
    rows.append({"DATE": dates[-1], "SYMBOL": "BBB", "SERIES": "EQ",
                 "CLOSE": 50, "VOLUME": 500})
    out = calculate(pd.DataFrame(rows)).set_index("SYMBOL")
    assert out.loc["AAA", "RETURN_5D_PCT"] == pytest.approx((121 / 116 - 1) * 100)
    assert pd.isna(out.loc["AAA", "RETURN_50D_PCT"])
    assert pd.isna(out.loc["AAA", "SMA_50"])
    assert out.loc["AAA", "HISTORY_SESSIONS"] == 22
    assert pd.isna(out.loc["BBB", "RETURN_5D_PCT"])
    assert pd.isna(out.loc["BBB", "SMA_20"])


import pytest
