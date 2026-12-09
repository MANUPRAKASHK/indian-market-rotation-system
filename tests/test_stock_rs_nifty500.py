import pandas as pd
import pytest

from scripts.stock_rs_nifty500 import calculate


def sample_frames(n=130, missing_stock_date=None):
    dates = pd.bdate_range("2026-01-01", periods=n)
    stock_close = [100.0] * n
    index_close = [100.0] * n
    stock_close[-1] = 110.0
    index_close[-1] = 105.0
    bhav = pd.DataFrame({
        "DATE": dates,
        "SYMBOL": "ABC",
        "SERIES": "EQ",
        "CLOSE": stock_close,
    })
    if missing_stock_date is not None:
        bhav = bhav.drop(index=missing_stock_date)
    indices = pd.DataFrame({
        "DATE": dates,
        "INDEX": "Nifty 500",
        "CLOSE": index_close,
    })
    master = pd.DataFrame([{
        "isin": "INE000A01000",
        "company_name": "ABC Limited",
        "nse_symbol": "ABC",
        "nse_series": "EQ",
        "segment": "MAIN_BOARD",
    }])
    return master, bhav, indices


def test_rs_is_stock_return_minus_nifty500_return_for_all_windows():
    master, bhav, indices = sample_frames()
    result = calculate(master, bhav, indices).iloc[0]
    for window in (5, 30, 60, 123):
        assert result[f"STOCK_RETURN_{window}D_PCT"] == pytest.approx(10.0)
        assert result[f"NIFTY500_RETURN_{window}D_PCT"] == pytest.approx(5.0)
        assert result[f"RS_VS_NIFTY500_{window}D_PP"] == pytest.approx(5.0)


def test_stock_and_benchmark_are_aligned_on_identical_dates():
    master, bhav, indices = sample_frames(missing_stock_date=125)
    result = calculate(master, bhav, indices).iloc[0]
    assert result["ALIGNED_SESSIONS"] == len(indices) - 1
    assert pd.notna(result["RS_VS_NIFTY500_123D_PP"])


def test_insufficient_history_is_not_filled_with_zero():
    master, bhav, indices = sample_frames(n=20)
    result = calculate(master, bhav, indices).iloc[0]
    assert pd.notna(result["RS_VS_NIFTY500_5D_PP"])
    assert pd.isna(result["RS_VS_NIFTY500_30D_PP"])
    assert pd.isna(result["RS_VS_NIFTY500_60D_PP"])
    assert pd.isna(result["RS_VS_NIFTY500_123D_PP"])
    assert result["DATA_STATUS"] == "AVAILABLE"


def test_missing_stock_series_is_explicit():
    master, bhav, indices = sample_frames()
    master.loc[0, "nse_symbol"] = "NOTLISTED"
    result = calculate(master, bhav, indices).iloc[0]
    assert result["DATA_STATUS"] == "NO_PRICE_SERIES"
    assert pd.isna(result["RS_VS_NIFTY500_5D_PP"])


def test_duplicate_isin_in_stock_master_is_rejected():
    master, bhav, indices = sample_frames()
    master = pd.concat([master, master], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate ISIN"):
        calculate(master, bhav, indices)


def test_nse_bhav_master_retains_all_current_nse_equity_series():
    from scripts.update_bhav import MASTER_SERIES
    assert {"EQ", "BE", "BZ", "SM", "ST", "SZ"}.issubset(MASTER_SERIES)
