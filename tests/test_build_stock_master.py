from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_stock_master import build_master, read_exchange_file


def test_nse_mainboard_and_sme_dual_listings_merge_by_isin(tmp_path):
    main = tmp_path / "nse_main.csv"
    sme = tmp_path / "bse_sme.csv"
    pd.DataFrame([{
        "SYMBOL": "ABC", "NAME OF COMPANY": "ABC Limited", "SERIES": "EQ",
        "ISIN NUMBER": "INE000A01000",
    }]).to_csv(main, index=False)
    pd.DataFrame([{
        "Security Code": "500001", "Security Id": "ABC", "Security Name": "ABC Limited",
        "ISIN No": "INE000A01000",
    }]).to_csv(sme, index=False)

    a = read_exchange_file(main, "NSE", "MAIN_BOARD")
    b = read_exchange_file(sme, "BSE", "SME")
    out = build_master(pd.concat([a, b], ignore_index=True),
                       pd.DataFrame(), "2026-12-09", "2026-12-09T00:00:00+00:00")

    assert len(out) == 1
    assert out.iloc[0]["isin"] == "INE000A01000"
    assert out.iloc[0].nse_symbol == "ABC"
    assert out.iloc[0].bse_scrip_code == "500001"
    assert out.iloc[0].exchange_listings == "BSE;NSE"
    assert out.iloc[0].segment == "REVIEW"
    assert out.iloc[0].record_status == "REVIEW"


def test_missing_isin_records_are_not_merged_by_company_name():
    rows = pd.DataFrame([
        {"isin": "", "company_name": "Same Name Ltd", "exchange": "NSE",
         "segment": "MAIN_BOARD", "nse_symbol": "SAME", "nse_series": "EQ",
         "bse_scrip_code": "", "bse_security_id": "", "listing_status": "ACTIVE",
         "listing_date": "", "source_file": "nse.csv"},
        {"isin": "", "company_name": "Same Name Ltd", "exchange": "BSE",
         "segment": "MAIN_BOARD", "nse_symbol": "", "nse_series": "",
         "bse_scrip_code": "500002", "bse_security_id": "SAME",
         "listing_status": "ACTIVE", "listing_date": "", "source_file": "bse.csv"},
    ])
    out = build_master(rows, pd.DataFrame(), "2026-12-09", "2026-12-09T00:00:00+00:00")
    assert len(out) == 2


def test_classification_is_joined_by_isin():
    rows = pd.DataFrame([{
        "isin": "INE000A01000", "company_name": "ABC Limited", "exchange": "NSE",
        "segment": "MAIN_BOARD", "nse_symbol": "ABC", "nse_series": "EQ",
        "bse_scrip_code": "", "bse_security_id": "", "listing_status": "ACTIVE",
        "listing_date": "", "source_file": "nse.csv",
    }])
    classification = pd.DataFrame([{
        "isin": "INE000A01000", "primary_sector_id": "MAC_IND",
        "primary_industry_id": "IND_INDUSTRIAL", "secondary_industry_ids": "",
        "custom_theme_tags": "Aerospace", "official_classification": "",
        "confidence_level": "HIGH", "verification_status": "VERIFIED",
    }])
    out = build_master(rows, classification, "2026-12-09", "2026-12-09T00:00:00+00:00")
    assert out.iloc[0].primary_sector_id == "MAC_IND"
    assert out.iloc[0].primary_industry_id == "IND_INDUSTRIAL"
    assert out.iloc[0].custom_theme_tags == "Aerospace"



def test_bse_standard_scrip_master_headers_and_equity_filter(tmp_path):
    source = tmp_path / "bse_scrip_master.csv"
    pd.DataFrame([
        {"Scrip Code": "500010", "Instrument Code": "XYZ", "Group Name": "A",
         "Scrip Name": "XYZ Limited", "ISIN CODE": "INE000B01000",
         "Security Type Flag": "EQ"},
        {"Scrip Code": "900010", "Instrument Code": "XYZMF", "Group Name": "MF",
         "Scrip Name": "XYZ Mutual Fund", "ISIN CODE": "INF000B01000",
         "Security Type Flag": "MF"},
    ]).to_csv(source, index=False)

    out = read_exchange_file(source, "BSE", "MAIN_BOARD")
    assert len(out) == 1
    assert out.iloc[0]["company_name"] == "XYZ Limited"
    assert out.iloc[0]["bse_scrip_code"] == "500010"
    assert out.iloc[0]["bse_security_id"] == "XYZ"
    assert out.iloc[0]["isin"] == "INE000B01000"
