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


def _weekly_frame(close, high, low, volume, symbol="PAT"):
    weeks = pd.date_range("2025-01-03", periods=len(close), freq="W-FRI")
    return pd.DataFrame({
        "WEEK_END": weeks, "SYMBOL": symbol, "SERIES": "EQ", "ISIN": "INE000P01000",
        "OPEN": close, "HIGH": high, "LOW": low, "CLOSE": close, "VOLUME": volume,
    })


def test_vcp_candidate_requires_three_narrowing_contractions_and_lower_volume():
    from scripts.phase3_technical_discovery import build_weekly_pattern_candidates

    close = [100.0] * 12
    high = [105.0] * 4 + [103.0] * 4 + [101.0] * 4
    low = [95.0] * 4 + [97.0] * 4 + [99.0] * 4
    volume = [1000.0] * 4 + [700.0] * 4 + [400.0] * 4
    out = build_weekly_pattern_candidates(_weekly_frame(close, high, low, volume))
    row = out.iloc[0]
    assert bool(row["VCP_CANDIDATE"]) is True
    assert row["VCP_RANGE_1_PCT"] > row["VCP_RANGE_2_PCT"] > row["VCP_RANGE_3_PCT"]
    assert row["VCP_VOLUME_RATIO_3_TO_1"] < 1


def test_flag_candidate_requires_prior_advance_compact_pause_and_volume_contraction():
    from scripts.phase3_technical_discovery import build_weekly_pattern_candidates

    impulse = [100 + i * 3 for i in range(12)]
    flag = [132, 131, 130, 131, 129, 130]
    close = impulse + flag
    high = [x + 2 for x in impulse] + [x + 2 for x in flag]
    low = [x - 2 for x in impulse] + [x - 2 for x in flag]
    volume = [1000.0] * 12 + [500.0] * 6
    out = build_weekly_pattern_candidates(_weekly_frame(close, high, low, volume))
    row = out.iloc[0]
    assert bool(row["FLAG_CANDIDATE"]) is True
    assert row["FLAG_PRIOR_ADVANCE_PCT"] >= 25
    assert row["FLAG_VOLUME_RATIO"] < 1


def test_cup_handle_candidate_requires_depth_rim_recovery_and_tight_handle():
    from scripts.phase3_technical_discovery import build_weekly_pattern_candidates

    left = [98.0] * 8
    down = [96, 92, 88, 84, 80, 76, 72, 70]
    recovery = [72, 75, 78, 82, 86, 90, 94, 96, 97, 98, 98, 98, 98, 98, 98, 98, 98, 98, 98, 98]
    handle = [96, 95, 94, 95]
    close = left + down + recovery + handle
    high = [100.0] * 8 + [x + 2 for x in down] + [x + 2 for x in recovery] + [x + 1 for x in handle]
    low = [96.0] * 8 + [x - 2 for x in down] + [x - 2 for x in recovery] + [x - 3 for x in handle]
    volume = [1000.0] * 36 + [500.0] * 4
    out = build_weekly_pattern_candidates(_weekly_frame(close, high, low, volume))
    row = out.iloc[0]
    assert bool(row["CUP_HANDLE_CANDIDATE"]) is True
    assert 12 <= row["CUP_DEPTH_PCT"] <= 35
    assert row["HANDLE_PULLBACK_PCT"] <= 15
