import pandas as pd
import pytest
from scripts.dated_security_identity import resolve_historical_isins,validate_symbol_map


def mapping(symbol,isin,start,end=""):
    return {"SYMBOL":symbol,"SERIES":"EQ","ISIN":isin,"VALID_FROM":start,"VALID_TO":end,
            "SOURCE_URL":"https://official.example/notice","VERIFICATION_STATUS":"VERIFIED_OFFICIAL"}


def daily(date,symbol,isin=""):
    return {"DATE":date,"SYMBOL":symbol,"SERIES":"EQ","ISIN":isin}


def test_exact_dated_mapping_resolves_blank_isin():
    out=resolve_historical_isins(pd.DataFrame([daily("2024-06-01","OLD")]),
        pd.DataFrame([mapping("OLD","INE000A01000","2024-01-01","2024-12-31")]))
    assert out.iloc[0]["ISIN_RESOLVED"]=="INE000A01000"
    assert out.iloc[0]["ISIN_RESOLUTION_STATUS"]=="RESOLVED_FROM_DATED_MAP"


def test_symbol_change_uses_distinct_validity_intervals_for_same_isin():
    m=pd.DataFrame([mapping("OLD","INE000A01000","2020-01-01","2024-06-30"),
                    mapping("NEW","INE000A01000","2024-07-01","")])
    d=pd.DataFrame([daily("2024-06-28","OLD"),daily("2024-07-02","NEW")])
    out=resolve_historical_isins(d,m)
    assert out["ISIN_RESOLVED"].tolist()==["INE000A01000","INE000A01000"]


def test_source_isin_is_never_overwritten_and_conflict_flagged():
    out=resolve_historical_isins(pd.DataFrame([daily("2024-06-01","ABC","INE000A01001")]),
        pd.DataFrame([mapping("ABC","INE000A01000","2024-01-01","")]))
    assert out.iloc[0]["ISIN_RESOLVED"]=="INE000A01001"
    assert out.iloc[0]["ISIN_RESOLUTION_STATUS"]=="IDENTITY_CONFLICT_REVIEW"


def test_unverified_mapping_and_overlapping_intervals_are_rejected():
    bad=mapping("ABC","INE000A01000","2024-01-01","")
    bad["VERIFICATION_STATUS"]="UNVERIFIED"
    with pytest.raises(ValueError,match="VERIFIED_OFFICIAL"):
        validate_symbol_map(pd.DataFrame([bad]))
    overlap=pd.DataFrame([mapping("ABC","INE000A01000","2024-01-01","2024-06-30"),
                          mapping("ABC","INE000A01001","2024-06-30","")])
    with pytest.raises(ValueError,match="Overlapping"):
        validate_symbol_map(overlap)


def test_unmapped_date_remains_unresolved():
    out=resolve_historical_isins(pd.DataFrame([daily("2025-01-01","ABC")]),
        pd.DataFrame([mapping("ABC","INE000A01000","2024-01-01","2024-12-31")]))
    assert out.iloc[0]["ISIN_RESOLVED"]==""
    assert out.iloc[0]["ISIN_RESOLUTION_STATUS"]=="UNRESOLVED"


def test_non_default_dataframe_index_does_not_change_identity_match():
    daily_frame=pd.DataFrame([daily("2024-06-01","ABC")],index=[99])
    out=resolve_historical_isins(daily_frame,
        pd.DataFrame([mapping("ABC","INE000A01000","2024-01-01","")]))
    assert out.iloc[0]["ISIN_RESOLVED"]=="INE000A01000"
