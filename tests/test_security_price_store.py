import pandas as pd

from scripts.build_verified_security_price_store import reconcile_prices


def raw_rows():
    return pd.DataFrame([
        {"exchange": "NSE", "trade_date": "2026-12-10", "symbol": "AAA", "series": "EQ",
         "instrument_code": "101", "isin": "INE000A01000", "open": 100, "high": 105,
         "low": 99, "close": 104, "volume": 1000, "validation_status": "VALID",
         "price_adjustment_status": "UNADJUSTED", "source_file": "nse.csv", "source_sha256": "abc"},
        {"exchange": "NSE", "trade_date": "2026-12-10", "symbol": "BBB", "series": "EQ",
         "instrument_code": pd.NA, "isin": pd.NA, "open": 50, "high": 55,
         "low": 49, "close": 54, "volume": 2000, "validation_status": "VALID",
         "price_adjustment_status": "UNADJUSTED", "source_file": "legacy.csv", "source_sha256": "def"},
    ])


def master_rows():
    return pd.DataFrame([
        {"SECURITY_ID": "S1", "LISTING_ID": "NSE:101:INE000A01000", "ISIN": "INE000A01000",
         "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD", "EXCHANGE_SECURITY_CODE": "101",
         "SYMBOL": "AAA", "SERIES": "EQ", "COMPANY_NAME": "Alpha Ltd",
         "EFFECTIVE_FROM": "2020-01-01", "EFFECTIVE_TO": "", "LISTING_STATUS": "ACTIVE",
         "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "official"},
    ])


def test_exact_exchange_code_maps_to_verified_listing_and_quarantines_symbol_only():
    prices, quarantine = reconcile_prices(raw_rows(), master_rows())
    assert len(prices) == 1
    assert prices.iloc[0]["SECURITY_ID"] == "S1"
    assert prices.iloc[0]["LISTING_ID"] == "NSE:101:INE000A01000"
    assert prices.iloc[0]["VERIFICATION_STATUS"] == "VERIFIED"
    assert len(quarantine) == 1
    assert quarantine.iloc[0]["QUARANTINE_REASON"].startswith("NO_EXCHANGE_CODE_OR_ISIN")


def test_exact_isin_can_map_when_exchange_code_is_absent():
    raw = raw_rows().iloc[[0]].copy()
    raw["instrument_code"] = pd.NA
    prices, quarantine = reconcile_prices(raw, master_rows())
    assert len(prices) == 1
    assert prices.iloc[0]["LISTING_ID"] == "NSE:101:INE000A01000"
    assert quarantine.empty


def test_code_and_isin_conflict_is_quarantined():
    raw = raw_rows().iloc[[0]].copy()
    raw["isin"] = "INE999Z01000"
    prices, quarantine = reconcile_prices(raw, master_rows())
    assert prices.empty
    assert quarantine.iloc[0]["QUARANTINE_REASON"] == "EXCHANGE_CODE_ISIN_CONFLICT"


def test_unverified_master_records_are_never_promoted():
    master = master_rows()
    master.loc[0, "VERIFICATION_STATUS"] = "PENDING_VERIFICATION"
    prices, quarantine = reconcile_prices(raw_rows().iloc[[0]], master)
    assert prices.empty
    assert quarantine.iloc[0]["QUARANTINE_REASON"] == "NO_VERIFIED_MASTER_MATCH_FOR_EXACT_EXCHANGE_CODE"
