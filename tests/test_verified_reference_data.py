import pandas as pd

from scripts.build_verified_reference_data import (
    build_bse_listings, build_calendar, build_nse_listings,
)


def test_nse_equity_list_maps_only_exact_isin_symbol_and_series():
    equity = pd.DataFrame([{
        "ISIN": "INE000A01000", "SYMBOL": "AAA", "SERIES": "EQ",
        "COMPANY_NAME": "Alpha Ltd", "LISTING_DATE": pd.Timestamp("2020-01-01"),
    }])
    mii = pd.DataFrame([
        {"CODE": "101", "SYMBOL": "AAA", "SERIES": "EQ", "NAME": "Alpha Ltd",
         "ISIN": "INE000A01000", "SECURITY_TYPE": "0"},
        {"CODE": "999", "SYMBOL": "OTHER", "SERIES": "EQ", "NAME": "Other Ltd",
         "ISIN": "INE000A01000", "SECURITY_TYPE": "0"},
    ])
    rows, quarantine = build_nse_listings(equity, mii, pd.DataFrame(),
                                          "NSE EQUITY_L official", "11122026")
    assert len(rows) == 1
    assert rows[0]["SECURITY_ID"] == "INE000A01000"
    assert rows[0]["LISTING_ID"] == "NSE:101:INE000A01000"
    assert rows[0]["VERIFICATION_STATUS"] == "VERIFIED"
    assert quarantine == []


def test_nse_ambiguous_same_identity_codes_require_exact_eod_evidence():
    equity = pd.DataFrame([{
        "ISIN": "INE000A01000", "SYMBOL": "AAA", "SERIES": "EQ",
        "COMPANY_NAME": "Alpha Ltd", "LISTING_DATE": pd.Timestamp("2020-01-01"),
    }])
    mii = pd.DataFrame([
        {"CODE": "101", "SYMBOL": "AAA", "SERIES": "EQ", "NAME": "Alpha Ltd",
         "ISIN": "INE000A01000", "SECURITY_TYPE": "0"},
        {"CODE": "102", "SYMBOL": "AAA", "SERIES": "EQ", "NAME": "Alpha Ltd",
         "ISIN": "INE000A01000", "SECURITY_TYPE": "0"},
    ])
    raw = pd.DataFrame([{"exchange": "NSE", "instrument_code": "102",
                         "isin": "INE000A01000", "trade_date": "2026-12-10"}])
    rows, quarantine = build_nse_listings(equity, mii, raw, "NSE official", "11122026")
    assert [row["LISTING_ID"] for row in rows] == ["NSE:102:INE000A01000"]
    assert quarantine == []


def test_bse_unique_code_uses_first_exact_eod_observation_for_historical_coverage():
    bse = pd.DataFrame([{
        "CODE": "500325", "SYMBOL": "ALPHA", "NAME": "Alpha Ltd", "ISIN": "INE000A01000",
        "SERIES": "A", "SECURITY_TYPE": "EQ", "BSE_MASTER_STATUS": "A",
    }])
    raw = pd.DataFrame([
        {"exchange": "BSE", "instrument_code": "500325", "isin": "INE000A01000", "trade_date": "2026-01-02"},
        {"exchange": "BSE", "instrument_code": "500325", "isin": "INE000A01000", "trade_date": "2026-12-10"},
    ])
    rows, quarantine = build_bse_listings(bse, raw, "BSE scrip master", pd.Timestamp("2026-12-10"))
    assert len(rows) == 1
    assert rows[0]["EFFECTIVE_FROM"] == "2026-01-02"
    assert rows[0]["EFFECTIVE_DATE_BASIS"] == "FIRST_EXACT_BSE_EOD_OBSERVATION"
    assert quarantine == []


def test_bse_duplicate_isin_selects_only_exact_code_observed_in_eod():
    bse = pd.DataFrame([
        {"CODE": "100325", "SYMBOL": "ALPHA#", "NAME": "Alpha Ltd", "ISIN": "INE000A01000",
         "SERIES": "A", "SECURITY_TYPE": "EQ", "BSE_MASTER_STATUS": "A"},
        {"CODE": "500325", "SYMBOL": "ALPHA", "NAME": "Alpha Ltd", "ISIN": "INE000A01000",
         "SERIES": "A", "SECURITY_TYPE": "EQ", "BSE_MASTER_STATUS": "A"},
    ])
    raw = pd.DataFrame([{"exchange": "BSE", "instrument_code": "500325",
                         "isin": "INE000A01000", "trade_date": "2026-12-10"}])
    rows, quarantine = build_bse_listings(bse, raw, "BSE scrip master", pd.Timestamp("2026-12-10"))
    assert len(rows) == 1
    assert rows[0]["LISTING_ID"] == "BSE:500325:INE000A01000"
    assert rows[0]["VERIFICATION_STATUS"] == "VERIFIED"
    assert quarantine == []


def test_bse_unresolved_duplicate_is_quarantined_and_sme_is_excluded():
    bse = pd.DataFrame([
        {"CODE": "100325", "SYMBOL": "ALPHA#", "NAME": "Alpha Ltd", "ISIN": "INE000A01000",
         "SERIES": "A", "SECURITY_TYPE": "EQ", "BSE_MASTER_STATUS": "A"},
        {"CODE": "500325", "SYMBOL": "ALPHA", "NAME": "Alpha Ltd", "ISIN": "INE000A01000",
         "SERIES": "A", "SECURITY_TYPE": "EQ", "BSE_MASTER_STATUS": "A"},
        {"CODE": "600001", "SYMBOL": "SMECO", "NAME": "SME Co", "ISIN": "INE000B01000",
         "SERIES": "M", "SECURITY_TYPE": "EQ", "BSE_MASTER_STATUS": "A"},
    ])
    rows, quarantine = build_bse_listings(bse, pd.DataFrame(),
                                          "BSE scrip master", pd.Timestamp("2026-12-10"))
    assert rows == []
    assert len(quarantine) == 1
    assert quarantine[0]["QUARANTINE_REASON"].startswith("AMBIGUOUS_BSE")


def test_bse_non_overlapping_code_history_gets_effective_intervals():
    bse = pd.DataFrame([
        {"CODE": "100325", "SYMBOL": "ALPHA#", "NAME": "Alpha Ltd", "ISIN": "INE000A01000",
         "SERIES": "A", "SECURITY_TYPE": "EQ", "BSE_MASTER_STATUS": "A"},
        {"CODE": "500325", "SYMBOL": "ALPHA", "NAME": "Alpha Ltd", "ISIN": "INE000A01000",
         "SERIES": "A", "SECURITY_TYPE": "EQ", "BSE_MASTER_STATUS": "A"},
    ])
    raw = pd.DataFrame([
        {"exchange": "BSE", "instrument_code": "100325", "isin": "INE000A01000", "trade_date": "2026-01-01"},
        {"exchange": "BSE", "instrument_code": "100325", "isin": "INE000A01000", "trade_date": "2026-03-01"},
        {"exchange": "BSE", "instrument_code": "500325", "isin": "INE000A01000", "trade_date": "2026-04-01"},
        {"exchange": "BSE", "instrument_code": "500325", "isin": "INE000A01000", "trade_date": "2026-12-10"},
    ])
    rows, quarantine = build_bse_listings(bse, raw, "BSE scrip master", pd.Timestamp("2026-12-10"))
    assert len(rows) == 2
    first = next(row for row in rows if row["LISTING_ID"] == "BSE:100325:INE000A01000")
    assert first["EFFECTIVE_FROM"] == "2026-01-01"
    assert first["EFFECTIVE_TO"] == "2026-03-01"
    assert quarantine == []


def test_calendar_uses_only_actual_verified_source_sessions_without_filling_gaps():
    manifest = {"sources": [
        {"exchange": "NSE", "trade_date_file": "20261209", "valid_rows": 10,
         "source_file": "nse.csv", "sha256": "abc"},
        {"exchange": "BSE", "trade_date_file": "20261210", "valid_rows": 12,
         "source_file": "bse.csv", "sha256": "def"},
        {"exchange": "NSE", "trade_date_file": "20261210", "valid_rows": 0,
         "source_file": "nse-empty.csv", "sha256": "ghi"},
    ]}
    calendar = build_calendar(manifest)
    assert set(calendar["EXCHANGE"]) == {"NSE", "BSE"}
    assert len(calendar) == 2
    assert calendar["SESSION_STATUS"].eq("OPEN").all()
    assert calendar["VERIFICATION_STATUS"].eq("VERIFIED").all()
