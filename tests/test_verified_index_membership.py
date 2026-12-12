import pandas as pd

from scripts.build_verified_index_membership import (
    build_membership, find_column, parse_weight,
)


def test_weight_parser_accepts_percentages_and_missing_values():
    assert parse_weight("12.34%") == 12.34
    assert parse_weight("1,234.5") == 1234.5
    assert pd.isna(parse_weight(""))


def test_verified_index_membership_matches_exact_isin_and_is_current_snapshot_only():
    master = pd.DataFrame([
        {"SECURITY_ID": "INE000A01000", "LISTING_ID": "NSE:1001:INE000A01000",
         "ISIN": "INE000A01000", "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD",
         "EXCHANGE_SECURITY_CODE": "1001", "LISTING_STATUS": "ACTIVE",
         "VERIFICATION_STATUS": "VERIFIED", "EFFECTIVE_FROM": "2020-01-01", "EFFECTIVE_TO": ""},
        {"SECURITY_ID": "INE000B01000", "LISTING_ID": "BSE:500001:INE000B01000",
         "ISIN": "INE000B01000", "EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD",
         "EXCHANGE_SECURITY_CODE": "500001", "LISTING_STATUS": "ACTIVE",
         "VERIFICATION_STATUS": "VERIFIED", "EFFECTIVE_FROM": "2020-01-01", "EFFECTIVE_TO": ""},
    ])
    index_history = pd.DataFrame([
        {"INDEX": "Nifty Auto", "CATEGORY": "Sector"},
        {"INDEX": "Nifty Auto", "CATEGORY": "Sector"},
    ])
    constituent = pd.DataFrame([
        {"_ISIN": "INE000A01000", "_SYMBOL": "AAA", "_WEIGHT": 2.5},
    ])
    membership, quarantine, reports = build_membership(
        master, index_history,
        {"Nifty Auto": (constituent, "https://www.niftyindices.com/IndexConstituent/ind_niftyauto_list.csv", "abc", [])},
        "2026-12-10",
    )
    assert len(membership) == 1
    row = membership.iloc[0]
    assert row["SECURITY_ID"] == "INE000A01000"
    assert row["LISTING_ID"] == "NSE:1001:INE000A01000"
    assert row["WEIGHT"] == 2.5
    assert row["EFFECTIVE_FROM"] == "2026-12-10"
    assert row["EFFECTIVE_DATE_BASIS"] == "CURRENT_CONSTITUENT_SNAPSHOT_AS_OF_LATEST_COMPLETED_EOD"
    assert quarantine.empty
    assert len(reports) == 1
    assert reports[0]["VERIFIED_MATCHES"] == 1


def test_membership_never_matches_by_symbol_when_isin_is_unknown():
    master = pd.DataFrame([{
        "SECURITY_ID": "INE000A01000", "LISTING_ID": "NSE:1001:INE000A01000",
        "ISIN": "INE000A01000", "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD",
        "EXCHANGE_SECURITY_CODE": "1001", "LISTING_STATUS": "ACTIVE",
        "VERIFICATION_STATUS": "VERIFIED", "EFFECTIVE_FROM": "2020-01-01", "EFFECTIVE_TO": "",
    }])
    index_history = pd.DataFrame([{"INDEX": "Nifty Auto", "CATEGORY": "Sector"}])
    constituent = pd.DataFrame([{"_ISIN": "INE999Z01000", "_SYMBOL": "AAA", "_WEIGHT": 2.5}])
    membership, quarantine, reports = build_membership(
        master, index_history, {"Nifty Auto": (constituent, "official.csv", "abc", [])},
        "2026-12-10",
    )
    assert membership.empty
    assert quarantine.iloc[0]["REASON"] == "NO_VERIFIED_ACTIVE_NSE_MAINBOARD_MATCH"


def test_duplicate_constituent_isin_is_quarantined():
    master = pd.DataFrame([{
        "SECURITY_ID": "INE000A01000", "LISTING_ID": "NSE:1001:INE000A01000",
        "ISIN": "INE000A01000", "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD",
        "EXCHANGE_SECURITY_CODE": "1001", "LISTING_STATUS": "ACTIVE",
        "VERIFICATION_STATUS": "VERIFIED", "EFFECTIVE_FROM": "2020-01-01", "EFFECTIVE_TO": "",
    }])
    index_history = pd.DataFrame([{"INDEX": "Nifty Auto", "CATEGORY": "Sector"}])
    constituent = pd.DataFrame([
        {"_ISIN": "INE000A01000", "_SYMBOL": "AAA", "_WEIGHT": 2.5},
        {"_ISIN": "INE000A01000", "_SYMBOL": "AAA2", "_WEIGHT": 1.5},
    ])
    membership, quarantine, reports = build_membership(
        master, index_history, {"Nifty Auto": (constituent, "official.csv", "abc", [])},
        "2026-12-10",
    )
    assert membership.empty
    assert len(quarantine) == 2
    assert quarantine["REASON"].eq("DUPLICATE_ISIN_IN_OFFICIAL_CONSTITUENT_FILE").all()
