import pandas as pd

from scripts.build_verified_classifications import (
    active_pairs_from_verified_master, benchmark_for_sector, build_classification, normalize_sector_label, slug,
)


def test_bse_sector_label_uses_explicit_sector_index_crosswalk():
    assert benchmark_for_sector("Information Technology") == "Nifty IT"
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
        {"INDEX": "Nifty IT", "CATEGORY": "Sector"},
        {"INDEX": "Nifty Bank", "CATEGORY": "Sector"},
    ])
    existing = pd.DataFrame([{
        "SECURITY_ID": "INE000A01000", "SECTOR_ID": "IT",
        "INDUSTRY_ID": "SOFTWARE", "BASIC_INDUSTRY_ID": "APPLICATION_SOFTWARE",
        "MACRO_ECONOMIC_SECTOR": "Information Technology",
        "SECTOR_LABEL": "Information Technology", "INDUSTRY_LABEL": "Software",
        "BASIC_INDUSTRY_LABEL": "Application Software",
        "THEME_IDS": "", "MARKET_CAP_GROUP": "", "EFFECTIVE_FROM": "2026-12-11",
        "EFFECTIVE_TO": "", "VERIFICATION_STATUS": "VERIFIED",
        "SOURCE": "BSE ComHeadernew API; code=500001; response_sha256=abc",
    }])
    classifications, mapping, quarantine, unmapped, crosswalk, report = build_classification(
        master, active, index_history, "2026-12-11", existing=existing, refresh=False
    )
    assert len(classifications) == 1
    assert classifications.iloc[0]["SECTOR_ID"] == "IT"
    assert len(mapping) == 1
    assert mapping.iloc[0]["BENCHMARK_INDEX"] == "Nifty IT"
    assert quarantine.empty
    assert unmapped.empty
    assert report["cached_classifications"] == 1
    assert crosswalk.iloc[0]["MAPPING_STATUS"] == "VERIFIED"


def test_bse_list_scrip_mismatch_is_quarantined_not_symbol_matched():
    master = pd.DataFrame([{
        "SECURITY_ID": "INE000A01000", "LISTING_ID": "BSE:500001:INE000A01000",
        "ISIN": "INE000A01000", "EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD",
        "EXCHANGE_SECURITY_CODE": "500001", "LISTING_STATUS": "ACTIVE",
        "VERIFICATION_STATUS": "VERIFIED", "EFFECTIVE_FROM": "2026-01-01",
    }])
    active = pd.DataFrame([{"SCRIP_CD": "500002", "ISIN_NUMBER": "INE000A01000"}])
    index_history = pd.DataFrame([{"INDEX": "Nifty Bank", "CATEGORY": "Sector"}])
    classifications, mapping, quarantine, unmapped, crosswalk, report = build_classification(
        master, active, index_history, "2026-12-11"
    )
    assert classifications.empty
    assert quarantine.iloc[0]["QUARANTINE_REASON"] == "BSE_LIST_SCRIP_API_DID_NOT_CONFIRM_ACTIVE_CODE_ISIN_PAIR"
    assert report["new_classifications_requested"] == 0


def test_sector_slug_is_stable_and_uses_official_sector_label():
    assert slug("Information Technology") == "INFORMATION_TECHNOLOGY"
    assert normalize_sector_label("  Consumer   Services ") == "CONSUMER SERVICES"

def test_bse_active_list_fallback_uses_only_verified_official_scrip_master_pairs():
    master = pd.DataFrame([
        {"EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD", "LISTING_STATUS": "ACTIVE",
         "VERIFICATION_STATUS": "VERIFIED", "EXCHANGE_SECURITY_CODE": "500001",
         "ISIN": "INE000A01000", "SOURCE": "BSE SCRIP/BSE_EQ_SCRIP_10122026.csv"},
        {"EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD", "LISTING_STATUS": "SUSPENDED",
         "VERIFICATION_STATUS": "VERIFIED", "EXCHANGE_SECURITY_CODE": "500002",
         "ISIN": "INE000B01000", "SOURCE": "BSE SCRIP/BSE_EQ_SCRIP_10122026.csv"},
        {"EXCHANGE": "BSE", "LISTING_SEGMENT": "SME", "LISTING_STATUS": "ACTIVE",
         "VERIFICATION_STATUS": "VERIFIED", "EXCHANGE_SECURITY_CODE": "600001",
         "ISIN": "INE000C01000", "SOURCE": "BSE SCRIP/BSE_EQ_SCRIP_10122026.csv"},
        {"EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD", "LISTING_STATUS": "ACTIVE",
         "VERIFICATION_STATUS": "VERIFIED", "EXCHANGE_SECURITY_CODE": "101",
         "ISIN": "INE000D01000", "SOURCE": "NSE MII"},
        {"EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD", "LISTING_STATUS": "ACTIVE",
         "VERIFICATION_STATUS": "PENDING_VERIFICATION", "EXCHANGE_SECURITY_CODE": "500003",
         "ISIN": "INE000E01000", "SOURCE": "BSE SCRIP/BSE_EQ_SCRIP_10122026.csv"},
    ])
    active, digest = active_pairs_from_verified_master(master)
    assert active.to_dict("records") == [
        {"SCRIP_CD": "500001", "ISIN_NUMBER": "INE000A01000"}
    ]
    assert len(digest) == 64



def test_bulk_bse_active_list_industry_avoids_per_scrip_metadata_requests():
    master = pd.DataFrame([{
        "SECURITY_ID": "INE000A01000", "LISTING_ID": "BSE:500001:INE000A01000",
        "ISIN": "INE000A01000", "EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD",
        "EXCHANGE_SECURITY_CODE": "500001", "LISTING_STATUS": "ACTIVE",
        "VERIFICATION_STATUS": "VERIFIED", "EFFECTIVE_FROM": "2026-01-01",
    }])
    active = pd.DataFrame([{
        "SCRIP_CD": "500001", "ISIN_NUMBER": "INE000A01000",
        "INDUSTRY": "Heavy Electrical Equipment",
    }])
    index_history = pd.DataFrame([{"INDEX": "Nifty Energy", "CATEGORY": "Sector"}])
    classifications, mapping, quarantine, unmapped, crosswalk, report = build_classification(
        master, active, index_history, "2026-12-11"
    )
    assert len(classifications) == 1
    row = classifications.iloc[0]
    assert row["INDUSTRY_LABEL"] == "Heavy Electrical Equipment"
    assert row["CLASSIFICATION_LEVEL"] == "BSE OFFICIAL INDUSTRY CLASSIFICATION (ACTIVE LIST)"
    assert row["VERIFICATION_STATUS"] == "VERIFIED"
    assert report["new_classifications_requested"] == 0
    assert quarantine.empty
    assert len(unmapped) == 1

def test_missing_bulk_industry_uses_exact_pair_verified_per_scrip_lookup(monkeypatch):
    import scripts.build_verified_classifications as module

    def verified_lookup(row):
        assert row["EXCHANGE_SECURITY_CODE"] == "500001"
        assert row["ISIN"] == "INE000A01000"
        return ({
            "SECURITY_ID": "INE000A01000", "SECTOR_ID": "BANKS",
            "INDUSTRY_ID": "BANKS", "BASIC_INDUSTRY_ID": "COMMERCIAL_BANKS",
            "MACRO_ECONOMIC_SECTOR": "Financial Services", "SECTOR_LABEL": "Banking",
            "INDUSTRY_LABEL": "Banks", "BASIC_INDUSTRY_LABEL": "Commercial Banks",
            "THEME_IDS": "", "MARKET_CAP_GROUP": "", "EFFECTIVE_FROM": "2026-12-11",
            "EFFECTIVE_TO": "", "VERIFICATION_STATUS": "VERIFIED",
            "SOURCE": "BSE ComHeadernew API; code=500001; response_sha256=test",
            "CLASSIFICATION_LEVEL": "BSE FOUR-LEVEL COMPANY CLASSIFICATION",
        }, None)

    monkeypatch.setattr(module, "classify_bse_listing", verified_lookup)
    master = pd.DataFrame([{
        "SECURITY_ID": "INE000A01000", "LISTING_ID": "BSE:500001:INE000A01000",
        "ISIN": "INE000A01000", "EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD",
        "EXCHANGE_SECURITY_CODE": "500001", "LISTING_STATUS": "ACTIVE",
        "VERIFICATION_STATUS": "VERIFIED", "EFFECTIVE_FROM": "2026-01-01",
    }])
    active = pd.DataFrame([{"SCRIP_CD": "500001", "ISIN_NUMBER": "INE000A01000"}])
    index_history = pd.DataFrame([{"INDEX": "Nifty Bank", "CATEGORY": "Sector"}])
    classifications, mapping, quarantine, unmapped, crosswalk, report = module.build_classification(
        master, active, index_history, "2026-12-11"
    )
    assert len(classifications) == 1
    assert classifications.iloc[0]["SECTOR_ID"] == "BANKS"
    assert len(mapping) == 1
    assert mapping.iloc[0]["BENCHMARK_INDEX"] == "Nifty Bank"
    assert quarantine.empty
    assert report["new_classifications_requested"] == 1
