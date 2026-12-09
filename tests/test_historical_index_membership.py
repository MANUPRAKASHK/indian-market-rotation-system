import pandas as pd
import pytest
from scripts.historical_index_membership import build_membership_intervals


def event(kind,date,url):
    return {"INDEX_NAME":"NIFTY CHEMICALS","ISIN":"INE000A01000","EVENT_TYPE":kind,
            "ANNOUNCEMENT_DATE":"2024-03-01","EFFECTIVE_DATE":date,
            "SOURCE_URL":url,"VERIFICATION_STATUS":"VERIFIED_OFFICIAL"}


def test_add_remove_events_create_exact_effective_interval():
    rows=[event("ADD","2024-03-18","https://official.example/add"),
          event("REMOVE","2025-03-24","https://official.example/remove")]
    intervals,review=build_membership_intervals(pd.DataFrame(rows))
    assert len(intervals)==1 and review.empty
    assert intervals.iloc[0]["EFFECTIVE_FROM"]=="2024-03-18"
    assert intervals.iloc[0]["EFFECTIVE_TO"]=="2025-03-23"


def test_open_membership_interval_has_no_invented_end_date():
    intervals,review=build_membership_intervals(pd.DataFrame([
        event("ADD","2024-03-18","https://official.example/add")]))
    assert intervals.iloc[0]["EFFECTIVE_TO"]==""
    assert intervals.iloc[0]["STATUS"]=="VERIFIED_OFFICIAL_OPEN_INTERVAL"
    assert review.empty


def test_removal_without_prior_verified_add_is_reviewed_not_backdated():
    intervals,review=build_membership_intervals(pd.DataFrame([
        event("REMOVE","2025-03-24","https://official.example/remove")]))
    assert intervals.empty
    assert "REMOVAL_WITHOUT_VERIFIED_PRIOR_ADD" in set(review["REVIEW_REASON"])


def test_unverified_or_missing_effective_date_is_not_activated():
    row=event("ADD","","https://official.example/add")
    row["VERIFICATION_STATUS"]="UNVERIFIED"
    intervals,review=build_membership_intervals(pd.DataFrame([row]))
    assert intervals.empty
    assert len(review)==1
    assert "MISSING_EFFECTIVE_DATE" in review.iloc[0]["REVIEW_REASON"]
    assert "SOURCE_NOT_VERIFIED_OFFICIAL" in review.iloc[0]["REVIEW_REASON"]


def test_multiple_index_memberships_are_kept_separately():
    a=event("ADD","2024-03-18","https://official.example/add-a")
    b=dict(a,INDEX_NAME="NIFTY INDIA DEFENCE",SOURCE_URL="https://official.example/add-b")
    intervals,review=build_membership_intervals(pd.DataFrame([a,b]))
    assert len(intervals)==2
    assert set(intervals["INDEX_NAME"])=={"NIFTY CHEMICALS","NIFTY INDIA DEFENCE"}
