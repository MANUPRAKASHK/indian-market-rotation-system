import pandas as pd

import pytest

from scripts.data_foundation import (
    adjust_prices_asof,
    calculate_coverage,
    import_price_files,
    validate_security_master,
    validate_trading_calendar,
)
from scripts.import_index_files import import_index_files


def security_master():
    return pd.DataFrame([
        {"SECURITY_ID": "SEC1", "LISTING_ID": "NSE1", "ISIN": "INE000A01000", "EXCHANGE": "NSE",
         "LISTING_SEGMENT": "MAIN_BOARD", "EXCHANGE_SECURITY_CODE": "AAA", "SYMBOL": "AAA",
         "SERIES": "EQ", "COMPANY_NAME": "A Ltd", "EFFECTIVE_FROM": "2020-01-01", "EFFECTIVE_TO": "",
         "LISTING_STATUS": "ACTIVE", "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "official fixture"},
        {"SECURITY_ID": "SEC1", "LISTING_ID": "BSE1", "ISIN": "INE000A01000", "EXCHANGE": "BSE",
         "LISTING_SEGMENT": "MAIN_BOARD", "EXCHANGE_SECURITY_CODE": "500001", "SYMBOL": "AAA",
         "SERIES": "A", "COMPANY_NAME": "A Ltd", "EFFECTIVE_FROM": "2022-01-01", "EFFECTIVE_TO": "",
         "LISTING_STATUS": "ACTIVE", "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "official fixture"},
    ])


def test_dual_listing_keeps_exchange_listing_identity_separate():
    result = validate_security_master(security_master())
    assert result["SECURITY_ID"].nunique() == 1
    assert result["LISTING_ID"].nunique() == 2
    assert set(result["EXCHANGE"]) == {"NSE", "BSE"}


def test_overlapping_listing_effective_rows_rejected():
    master = security_master()
    extra = master.iloc[[0]].copy()
    extra["SYMBOL"] = "NEW"
    extra["EFFECTIVE_FROM"] = "2021-01-01"
    master = pd.concat([master, extra], ignore_index=True)
    with pytest.raises(ValueError, match="Overlapping LISTING_ID"):
        validate_security_master(master)


def test_price_import_matches_exchange_code_and_quarantines_ambiguous_or_unverified(tmp_path):
    source = tmp_path / "eod.csv"
    pd.DataFrame([
        {"DATE": "2026-01-02", "SECURITY_CODE": "AAA", "SYMBOL": "AAA", "SERIES": "EQ", "CLOSE": 10},
        {"DATE": "2026-01-02", "SECURITY_CODE": "UNKNOWN", "SYMBOL": "X", "SERIES": "EQ", "CLOSE": 5},
    ]).to_csv(source, index=False)
    prices, rejected, manifest = import_price_files([source], "NSE", security_master())
    assert len(prices) == 1
    assert prices.iloc[0]["LISTING_ID"] == "NSE1"
    assert prices.iloc[0]["PRICE_ADJUSTMENT_STATUS"] == "UNKNOWN"
    assert len(rejected) == 1
    assert rejected.iloc[0]["REASON"] == "NO EFFECTIVE SECURITY MASTER MATCH"
    assert manifest.iloc[0]["ACCEPTED_COUNT"] == 1


def test_conflicting_duplicate_price_is_quarantined_not_selected(tmp_path):
    master = security_master()
    rows = pd.DataFrame([
        {"TRADE_DATE": "2026-01-02", "SECURITY_ID": "SEC1", "LISTING_ID": "NSE1", "ISIN": "INE000A01000",
         "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD", "EXCHANGE_SECURITY_CODE": "AAA", "SYMBOL": "AAA",
         "SERIES": "EQ", "CLOSE": 10, "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED", "VERIFICATION_STATUS": "VERIFIED"},
        {"TRADE_DATE": "2026-01-02", "SECURITY_ID": "SEC1", "LISTING_ID": "NSE1", "ISIN": "INE000A01000",
         "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD", "EXCHANGE_SECURITY_CODE": "AAA", "SYMBOL": "AAA",
         "SERIES": "EQ", "CLOSE": 11, "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED", "VERIFICATION_STATUS": "VERIFIED"},
    ])
    # Existing normalized rows and new source rows share the same key.
    new = rows.iloc[[0]].copy()
    from scripts.data_foundation import import_price_files
    path = tmp_path / "corrected.csv"
    new.rename(columns={"TRADE_DATE": "DATE"}).to_csv(path, index=False)
    prices, quarantine, _ = import_price_files([path], "NSE", master, rows)
    assert prices.empty
    assert quarantine["REASON"].eq("CONFLICTING CLOSE FOR TRADE_DATE/LISTING_ID").all()


def test_calendar_does_not_infer_holiday_from_absence_and_coverage_counts_missing_prices():
    calendar = pd.DataFrame([
        {"EXCHANGE": "NSE", "SESSION_DATE": "2026-01-02", "SESSION_STATUS": "OPEN",
         "SOURCE": "official calendar", "VERIFICATION_STATUS": "VERIFIED"},
        {"EXCHANGE": "NSE", "SESSION_DATE": "2026-01-03", "SESSION_STATUS": "HOLIDAY",
         "SOURCE": "official calendar", "VERIFICATION_STATUS": "VERIFIED"},
    ])
    cal = validate_trading_calendar(calendar)
    prices = pd.DataFrame(columns=["TRADE_DATE", "LISTING_ID", "EXCHANGE", "LISTING_SEGMENT", "CLOSE",
                                   "PRICE_ADJUSTMENT_STATUS", "VERIFICATION_STATUS"])
    report = calculate_coverage(prices, security_master(), cal)
    nse_main = report[(report["EXCHANGE"] == "NSE") & (report["LISTING_SEGMENT"] == "MAIN_BOARD")].iloc[0]
    assert nse_main["OPEN_CALENDAR_SESSIONS"] == 1
    assert nse_main["MISSING_PRICE_OBSERVATIONS"] == 1
    assert report.loc[report["EXCHANGE"] == "BSE", "CALENDAR_VERIFICATION_STATUS"].eq("NOT AVAILABLE").all()


def test_corporate_action_factor_is_applied_only_to_verified_pre_ex_date_history():
    prices = pd.DataFrame([
        {"TRADE_DATE": "2025-12-31", "LISTING_ID": "L1", "OPEN": 100, "HIGH": 105, "LOW": 99,
         "CLOSE": 104, "VOLUME": 1000, "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED"},
        {"TRADE_DATE": "2026-01-02", "LISTING_ID": "L1", "OPEN": 52, "HIGH": 54, "LOW": 50,
         "CLOSE": 53, "VOLUME": 2000, "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED"},
    ])
    actions = pd.DataFrame([{"SECURITY_ID": "SEC1", "LISTING_ID": "L1", "ACTION_TYPE": "SPLIT",
                             "EX_DATE": "2026-01-02", "ADJUSTMENT_FACTOR": .5,
                             "SOURCE": "official fixture", "VERIFICATION_STATUS": "VERIFIED"}])
    adjusted = adjust_prices_asof(prices, actions, "2026-01-02")
    assert adjusted.iloc[0]["CLOSE"] == 52
    assert adjusted.iloc[0]["VOLUME"] == 2000
    assert adjusted.iloc[1]["CLOSE"] == 53
    assert adjusted["PRICE_ADJUSTMENT_STATUS"].eq("ADJUSTED").all()


def test_unverified_corporate_action_does_not_adjust_prices():
    prices = pd.DataFrame([{"TRADE_DATE": "2025-12-31", "LISTING_ID": "L1", "CLOSE": 100,
                            "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED"}])
    actions = pd.DataFrame([{"SECURITY_ID": "SEC1", "LISTING_ID": "L1", "ACTION_TYPE": "SPLIT",
                             "EX_DATE": "2026-01-02", "ADJUSTMENT_FACTOR": .5,
                             "SOURCE": "unverified", "VERIFICATION_STATUS": "PENDING_VERIFICATION"}])
    adjusted = adjust_prices_asof(prices, actions, "2026-01-03")
    assert adjusted.iloc[0]["CLOSE"] == 100
    assert adjusted.iloc[0]["PRICE_ADJUSTMENT_STATUS"] == "UNADJUSTED"


def test_index_file_import_preserves_existing_contract_and_quarantines_conflicts(tmp_path):
    path = tmp_path / "index.csv"
    pd.DataFrame([
        {"DATE": "2026-01-02", "INDEX_NAME": "Nifty 500", "OPEN": 100, "HIGH": 105,
         "LOW": 99, "CLOSE": 104, "CATEGORY": "Broad"},
        {"DATE": "2026-01-02", "INDEX_NAME": "Nifty 500", "OPEN": 100, "HIGH": 106,
         "LOW": 99, "CLOSE": 105, "CATEGORY": "Broad"},
    ]).to_csv(path, index=False)
    result, quarantine, manifest = import_index_files([path])
    assert result.empty
    assert quarantine["REASON"].eq("CONFLICTING CLOSE FOR DATE/INDEX").all()
    assert manifest.iloc[0]["ACCEPTED_COUNT"] == 2
