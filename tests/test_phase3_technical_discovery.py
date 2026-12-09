import pandas as pd
import pytest

from scripts.phase3_technical_discovery import build_daily_indicators, build_weekly_ema20_scan


def test_breakout_reference_excludes_current_bar():
    dates = pd.bdate_range("2025-01-01", periods=253)
    closes = [100.0] * 252 + [110.0]
    daily = pd.DataFrame({
        "DATE": dates, "SYMBOL": "AAA", "SERIES": "EQ", "ISIN": "INE000A01000",
        "OPEN": closes, "HIGH": closes, "LOW": closes, "CLOSE": closes, "VOLUME": 1000,
    })
    out = build_daily_indicators(daily)
    last = out.iloc[-1]
    assert last["PRIOR_252D_HIGH"] == 100
    assert bool(last["NEW_252D_CLOSING_HIGH"]) is True
    assert last["DISTANCE_TO_252D_HIGH_PCT"] == pytest.approx(10.0)


def test_insufficient_history_does_not_create_52_week_signal():
    dates = pd.bdate_range("2026-01-01", periods=80)
    close = [100 + i for i in range(80)]
    daily = pd.DataFrame({
        "DATE": dates, "SYMBOL": "BBB", "SERIES": "EQ", "ISIN": "INE000B01000",
        "OPEN": close, "HIGH": close, "LOW": close, "CLOSE": close, "VOLUME": 1000,
    })
    out = build_daily_indicators(daily)
    assert out["PRIOR_252D_HIGH"].isna().all()
    assert not out["NEW_252D_CLOSING_HIGH"].any()


def test_weekly_ema20_requires_20_completed_weekly_rows():
    weeks = pd.date_range("2025-01-03", periods=20, freq="W-FRI")
    close = [100 + i for i in range(20)]
    weekly = pd.DataFrame({
        "WEEK_END": weeks, "SYMBOL": "CCC", "SERIES": "EQ", "ISIN": "INE000C01000",
        "OPEN": close, "HIGH": [x + 2 for x in close], "LOW": [x - 2 for x in close],
        "CLOSE": close, "VOLUME": 10000, "SESSION_COUNT": 5,
    })
    out = build_weekly_ema20_scan(weekly)
    assert len(out) == 1
    assert out.iloc[0]["WEEKLY_EMA20"] > 0
    assert bool(out.iloc[0]["WICK_TOUCHED_EMA20"]) is False


def test_invalid_ohlc_is_rejected():
    dates = pd.bdate_range("2026-01-01", periods=2)
    daily = pd.DataFrame({
        "DATE": dates, "SYMBOL": "DDD", "SERIES": "EQ", "ISIN": "INE000D01000",
        "OPEN": [100, 100], "HIGH": [99, 101], "LOW": [98, 99], "CLOSE": [98, 100], "VOLUME": 1000,
    })
    with pytest.raises(ValueError, match="Invalid OHLC"):
        build_daily_indicators(daily)


def test_weekly_base_scan_uses_close_zone_and_separate_wick_range():
    from scripts.phase3_technical_discovery import build_weekly_base_candidates

    weeks = pd.date_range("2024-01-05", periods=104, freq="W-FRI")
    weekly = pd.DataFrame({
        "WEEK_END": weeks, "SYMBOL": "BASE", "SERIES": "EQ", "ISIN": "INE000E01000",
        "OPEN": [100.0] * 104, "CLOSE": [100.0] * 104,
        "HIGH": [105.0] * 52 + [102.0] * 52,
        "LOW": [95.0] * 52 + [98.0] * 52,
        "VOLUME": [10000.0] * 52 + [5000.0] * 52,
    })
    out = build_weekly_base_candidates(weekly)
    row = out[out["WINDOW_WEEKS"].eq(104)].iloc[0]
    assert row["CLOSE_ZONE_WIDTH_PCT"] == pytest.approx(0.0)
    assert row["FULL_WICK_RANGE_WIDTH_PCT"] == pytest.approx(10.0)
    assert row["RANGE_CONTRACTION_RATIO"] < 1.0
    assert row["VOLUME_CONTRACTION_RATIO"] < 1.0
    assert bool(row["HIGHER_LOW_STRUCTURE"]) is True
    assert bool(row["BASIC_CONTRACTION_CANDIDATE"]) is True


def test_daily_ma_compression_is_reported_only_with_all_three_averages():
    dates = pd.bdate_range("2025-01-01", periods=253)
    close = [100.0] * 253
    daily = pd.DataFrame({
        "DATE": dates, "SYMBOL": "COMP", "SERIES": "EQ", "ISIN": "INE000F01000",
        "OPEN": close, "HIGH": close, "LOW": close, "CLOSE": close, "VOLUME": 1000,
    })
    out = build_daily_indicators(daily)
    assert pd.isna(out.iloc[198]["MA_COMPRESSION_WIDTH_PCT"])
    assert out.iloc[-1]["MA_COMPRESSION_WIDTH_PCT"] == pytest.approx(0.0)
    assert bool(out.iloc[-1]["MA_COMPRESSED_WITHIN_3PCT"]) is True
