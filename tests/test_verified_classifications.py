import pandas as pd

from scripts.build_verified_classifications import (
    benchmark_for_sector, build_classification, normalize_sector_label, slug,
)


def test_bse_sector_label_uses_explicit_sector_index_crosswalk():
    assert benchmark_for_sector("Consumer Services") == "Nifty Serv Sector"
    assert benchmark_for_sector("Banks") == "Nifty Bank"
    assert benchmark_for_sector("Information Technology") == "Nifty IT"
    assert benchmark_for_sector("Unclassified Industrial Activity") == ""


def test_classification_is_reused_only_for_exact_security_id_and_benchmark_mapped():
    master = pd.DataFrame([{
        "SECURITY_ID": "INE000A01000", "LISTING_ID": "BSE:500001:INE000A01000",
        "ISIN": "INE000A01000", "EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD",
        "EXCHANGE_SECURITY_CODE": "500001", "LISTING_STATUS": "ACTIVE",
        "VERIFICATION_STATUS": "VERIFIED", "EFFECTIVE_FROM": "2026-01-01",
    }])
    active = pd.DataFrame([{"SCRIP_CD": "500001", "ISIN_NUMBER": "INE000A01000"}])
    index_history = pd.DataFrame([
        {"INDEX": "Nifty Serv Sector", "CATEGORY": "Sector"},
        {"INDEX": "Nifty Bank", "CATEGORY": "Sector"},
    ])
    existing = pd.DataFrame([{
        "SECURITY_ID": "INE000A01000", "SECTOR_ID": "CONSUMER_SERVICES",
        "INDUSTRY_ID": "RETAILING", "BASIC_INDUSTRY_ID": "E_RETAIL",
        "MACRO_ECONOMIC_SECTOR": "Consumer Discretionary",
        "SECTOR_LABEL": "Consumer Services", "INDUSTRY_LABEL": "Retailing",
        "BASIC_INDUSTRY_LABEL": "E-Retail / E-Commerce",
        "THEME_IDS": "", "MARKET_CAP_GROUP": "", "EFFECTIVE_FROM": "2026-12-11",
        "EFFECTIVE_TO": "", "VERIFICATION_STATUS": "VERIFIED",
        "SOURCE": "BSE ComHeadernew API; code=500001; response_sha256=abc",
    }])
    classifications, mapping, quarantine, unmapped, report = build_classification(
        master, active, index_history, "2026-12-11", existing=existing, refresh=False
    )
    assert len(classifications) == 1
    assert classifications.iloc[0]["SECTOR_ID"] == "CONSUMER_SERVICES"
    assert len(mapping) == 1
    assert mapping.iloc[0]["BENCHMARK_INDEX"] == "Nifty Serv Sector"
    assert quarantine.empty
    assert unmapped.empty
    assert report["cached_classifications"] == 1


def test_bse_list_scrip_mismatch_is_quarantined_not_symbol_matched():
    master = pd.DataFrame([{
        "SECURITY_ID": "INE000A01000", "LISTING_ID": "BSE:500001:INE000A01000",
        "ISIN": "INE000A01000", "EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD",
        "EXCHANGE_SECURITY_CODE": "500001", "LISTING_STATUS": "ACTIVE",
        "VERIFICATION_STATUS": "VERIFIED", "EFFECTIVE_FROM": "2026-01-01",
    }])
    active = pd.DataFrame([{"SCRIP_CD": "500002", "ISIN_NUMBER": "INE000A01000"}])
    index_history = pd.DataFrame([{"INDEX": "Nifty Bank", "CATEGORY": "Sector"}])
    classifications, mapping, quarantine, unmapped, report = build_classification(
        master, active, index_history, "2026-12-11"
    )
    assert classifications.empty
    assert quarantine.iloc[0]["QUARANTINE_REASON"] == "BSE_LIST_SCRIP_API_DID_NOT_CONFIRM_ACTIVE_CODE_ISIN_PAIR"
    assert report["new_classifications_requested"] == 0


def test_sector_slug_is_stable_and_uses_official_sector_label():
    assert slug("Consumer Services") == "CONSUMER_SERVICES"
    assert normalize_sector_label("  Consumer   Services ") == "CONSUMER SERVICES"
