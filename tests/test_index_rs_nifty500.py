import pandas as pd
import pytest

from scripts.index_rs_nifty500 import calculate_index_rs


def fixtures(n=130):
    dates = pd.bdate_range("2026-01-01", periods=n)
    history = pd.DataFrame([
        {"DATE": d, "INDEX": name, "CLOSE": value}
        for name, values in {
            "Nifty 500": [100.0] * (n - 1) + [105.0],
            "Nifty IT": [100.0] * (n - 1) + [115.0],
            "Nifty Pharma": [100.0] * (n - 1) + [110.0],
        }.items()
        for d, value in zip(dates, values)
    ])
    registry = pd.DataFrame([
        {"index_name": "Nifty 500", "index_type": "BROAD_MARKET", "family": "Broad Market", "rotation_role": "benchmark"},
        {"index_name": "Nifty IT", "index_type": "SECTOR", "family": "Sectoral", "rotation_role": "sector"},
        {"index_name": "Nifty Pharma", "index_type": "SECTOR", "family": "Sectoral", "rotation_role": "sector"},
        {"index_name": "Nifty Midcap Pharma", "index_type": "SECTOR", "family": "Sectoral", "rotation_role": "sector"},
    ])
    return history, registry


def test_index_rs_is_index_return_minus_nifty500_for_all_windows():
    history, registry = fixtures()
    result = calculate_index_rs(history, registry).set_index("INDEX_NAME")
    for window in (5, 30, 60, 123):
        assert result.loc["Nifty IT", f"INDEX_RETURN_{window}D_PCT"] == pytest.approx(15.0)
        assert result.loc["Nifty IT", f"NIFTY500_RETURN_{window}D_PCT"] == pytest.approx(5.0)
        assert result.loc["Nifty IT", f"RS_VS_NIFTY500_{window}D_PP"] == pytest.approx(10.0)
        assert result.loc["Nifty 500", f"RS_VS_NIFTY500_{window}D_PP"] == pytest.approx(0.0)


def test_every_catalogue_index_is_retained_even_without_price_history():
    history, registry = fixtures()
    result = calculate_index_rs(history, registry).set_index("INDEX_NAME")
    assert len(result) == 4
    assert result.loc["Nifty Midcap Pharma", "PRICE_STATUS"] == "INDEX_PRICE_HISTORY_UNAVAILABLE"
    assert pd.isna(result.loc["Nifty Midcap Pharma", "RS_VS_NIFTY500_5D_PP"])


def test_exact_benchmark_sessions_are_required():
    history, registry = fixtures()
    missing_date = pd.bdate_range("2026-01-01", periods=130)[100]
    history = history[~((history.INDEX == "Nifty IT") & (pd.to_datetime(history.DATE) == missing_date))]
    result = calculate_index_rs(history, registry).set_index("INDEX_NAME")
    assert pd.isna(result.loc["Nifty IT", "RS_VS_NIFTY500_123D_PP"])
    assert result.loc["Nifty IT", "RS_STATUS_123D"] == "MISSING_EXACT_BENCHMARK_SESSION"


def test_missing_latest_index_session_is_not_reported_as_current():
    history, registry = fixtures()
    latest = pd.to_datetime(history.DATE).max()
    history = history[~((history.INDEX == "Nifty IT") & (pd.to_datetime(history.DATE) == latest))]
    result = calculate_index_rs(history, registry).set_index("INDEX_NAME")
    assert result.loc["Nifty IT", "PRICE_STATUS"] == "STALE_INDEX_PRICE"
    assert pd.isna(result.loc["Nifty IT", "RS_VS_NIFTY500_5D_PP"])


def test_insufficient_benchmark_history_is_blank():
    history, registry = fixtures(n=20)
    result = calculate_index_rs(history, registry).set_index("INDEX_NAME")
    assert pd.isna(result.loc["Nifty IT", "RS_VS_NIFTY500_30D_PP"])
    assert result.loc["Nifty IT", "RS_STATUS_30D"] == "INSUFFICIENT_BENCHMARK_HISTORY"
