import json
import pandas as pd
from scripts.build_identity_review import build_ledgers

def test_builds_separate_exchange_aliases_without_assigning_ids():
    bse = pd.DataFrame([
        {"ISIN":"INE000A01000","BSE_SCRIP_CODE":"100001","BSE_SYMBOL":"AAA#","BSE_COMPANY_NAME":"AAA LTD","BSE_SERIES":"A","BSE_SOURCE_DATE":"20261210","NSE_SOURCE_DATE":"20261204","NSE_MATCH_COUNT":"1","NSE_IDENTITY_CANDIDATES_JSON":json.dumps([{"CODE":"1234","SYMBOL":"AAA","NAME":"AAA LTD","SERIES":"EQ","NORMAL_MARKET_ELIGIBILITY":"1","STATUS":"2","TRADABLE":"1"}]),"BHAVCOPY_DATE":"2026-12-10","BHAVCOPY_CODE_MATCH":"False","DUPLICATE_ISIN_GROUP_STATUS":"","BSE_LISTING_DATE":"","BSE_REMOVAL_DATE":""},
        {"ISIN":"INE000A01000","BSE_SCRIP_CODE":"500001","BSE_SYMBOL":"AAA","BSE_COMPANY_NAME":"AAA LTD","BSE_SERIES":"A","BSE_SOURCE_DATE":"20261210","NSE_SOURCE_DATE":"20261204","NSE_MATCH_COUNT":"1","NSE_IDENTITY_CANDIDATES_JSON":json.dumps([{"CODE":"1234","SYMBOL":"AAA","NAME":"AAA LTD","SERIES":"EQ","NORMAL_MARKET_ELIGIBILITY":"1","STATUS":"2","TRADABLE":"1"}]),"BHAVCOPY_DATE":"2026-12-10","BHAVCOPY_CODE_MATCH":"True","DUPLICATE_ISIN_GROUP_STATUS":"ONE_CANDIDATE_CODE_CONFIRMED_IN_CURRENT_BHAVCOPY","BSE_LISTING_DATE":"","BSE_REMOVAL_DATE":""},
    ])
    look = pd.DataFrame([{"ISIN":"INE000A01000","NSE_CODES_OBSERVED":"1234","NSE_CODE_OBSERVED_DATES_JSON":'{"1234":["20261210"]}',"NSE_IDENTITY_LOOKBACK_STATUS":"ONE_NSE_CANDIDATE_CODE_OBSERVED_IN_LOOKBACK"}])
    security, listing, aliases, summary = build_ledgers(bse, look)
    assert len(security) == 1
    assert security.iloc[0]["SECURITY_ID"] == ""
    assert len(listing) == 1 and listing.iloc[0]["EXCHANGE"] == "BSE"
    assert set(aliases["EXCHANGE"]) == {"BSE", "NSE"}
    assert set(aliases.loc[aliases["EXCHANGE"].eq("BSE"), "IDENTIFIER_VALUE"]) == {"100001", "500001"}
    assert aliases.loc[aliases["EXCHANGE"].eq("NSE"), "IDENTIFIER_VALUE"].item() == "1234"
    assert summary["status"] == "REVIEW_ONLY_NOT_PRODUCTION_MASTER"

def test_rejects_malformed_identity_json():
    bse = pd.DataFrame([{"ISIN":"INE000A01000","BSE_SCRIP_CODE":"500001","BSE_SYMBOL":"AAA","BSE_COMPANY_NAME":"AAA LTD","BSE_SERIES":"A","BSE_SOURCE_DATE":"20261210","NSE_SOURCE_DATE":"20261204","NSE_MATCH_COUNT":"1","NSE_IDENTITY_CANDIDATES_JSON":"not-json","BHAVCOPY_DATE":"2026-12-10","BHAVCOPY_CODE_MATCH":"True","DUPLICATE_ISIN_GROUP_STATUS":"","BSE_LISTING_DATE":"","BSE_REMOVAL_DATE":""}])
    look = pd.DataFrame(columns=["ISIN","NSE_CODES_OBSERVED","NSE_CODE_OBSERVED_DATES_JSON","NSE_IDENTITY_LOOKBACK_STATUS"])
    try:
        build_ledgers(bse, look)
    except ValueError as exc:
        assert "Invalid identity JSON" in str(exc)
    else:
        raise AssertionError("malformed identity JSON was accepted")
