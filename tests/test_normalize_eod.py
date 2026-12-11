import pandas as pd

from scripts.normalize_eod import combine_frames


def frame(exchange="NSE", code="123"):
    return pd.DataFrame([{
        "exchange": exchange,
        "trade_date": pd.Timestamp("2026-12-10").date(),
        "symbol": "TEST",
        "series": "EQ",
        "instrument_code": code,
        "close": 100.0,
        "validation_status": "VALID",
    }])


def test_combines_nse_and_bse_without_cross_exchange_collision():
    result = combine_frames([frame("NSE", "123"), frame("BSE", "123")])
    assert len(result) == 2
    assert set(result["exchange"]) == {"NSE", "BSE"}
    assert set(result["validation_status"]) == {"VALID"}


def test_duplicate_exchange_date_instrument_is_flagged_not_dropped():
    result = combine_frames([frame(), frame()])
    assert len(result) == 2
    assert set(result["validation_status"]) == {"REVIEW"}


def test_symbol_series_fallback_when_instrument_code_missing():
    first = frame().drop(columns=["instrument_code"])
    result = combine_frames([first, first.copy()])
    assert len(result) == 2
    assert set(result["validation_status"]) == {"REVIEW"}


def test_existing_parquet_rows_are_included_for_append_duplicate_check():
    result = combine_frames([frame()], existing=frame())
    assert len(result) == 2
    assert set(result["validation_status"]) == {"REVIEW"}
