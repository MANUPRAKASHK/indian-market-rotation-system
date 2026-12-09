#!/usr/bin/env python3
"""Build auditable historical index-membership intervals from official dated events.

Input is a manually captured/verified event CSV. This module does not scrape
notices or infer dates from review calendars/current constituent snapshots.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import pandas as pd

REQUIRED = {"INDEX_NAME","ISIN","EVENT_TYPE","ANNOUNCEMENT_DATE","EFFECTIVE_DATE","SOURCE_URL","VERIFICATION_STATUS"}
OUTPUT = ["INDEX_NAME","ISIN","EFFECTIVE_FROM","EFFECTIVE_TO","SOURCE_URL_FROM","SOURCE_URL_TO","STATUS","REVIEW_REASON"]


def build_membership_intervals(events: pd.DataFrame) -> tuple[pd.DataFrame,pd.DataFrame]:
    missing = REQUIRED - set(events.columns)
    if missing:
        raise ValueError(f"Membership events missing columns: {sorted(missing)}")
    d=events.copy()
    for c in ["INDEX_NAME","ISIN","EVENT_TYPE","SOURCE_URL","VERIFICATION_STATUS"]:
        d[c]=d[c].fillna("").astype(str).str.strip()
    d["INDEX_NAME"]=d["INDEX_NAME"].str.upper()
    d["ISIN"]=d["ISIN"].str.upper()
    d["EVENT_TYPE"]=d["EVENT_TYPE"].str.upper()
    d["ANNOUNCEMENT_DATE"]=pd.to_datetime(d["ANNOUNCEMENT_DATE"],errors="coerce")
    d["EFFECTIVE_DATE"]=pd.to_datetime(d["EFFECTIVE_DATE"],errors="coerce")
    invalid=[]
    usable=[]
    for idx,row in d.iterrows():
        reasons=[]
        if not row["INDEX_NAME"]: reasons.append("MISSING_INDEX_NAME")
        if len(row["ISIN"])!=12: reasons.append("INVALID_ISIN")
        if row["EVENT_TYPE"] not in {"ADD","REMOVE"}: reasons.append("INVALID_EVENT_TYPE")
        if pd.isna(row["ANNOUNCEMENT_DATE"]): reasons.append("MISSING_ANNOUNCEMENT_DATE")
        if pd.isna(row["EFFECTIVE_DATE"]): reasons.append("MISSING_EFFECTIVE_DATE")
        if not row["SOURCE_URL"]: reasons.append("MISSING_SOURCE_URL")
        if row["VERIFICATION_STATUS"]!="VERIFIED_OFFICIAL": reasons.append("SOURCE_NOT_VERIFIED_OFFICIAL")
        if reasons:
            invalid.append({"ROW_INDEX":idx,"INDEX_NAME":row["INDEX_NAME"],"ISIN":row["ISIN"],
                            "EVENT_TYPE":row["EVENT_TYPE"],"REVIEW_REASON":";".join(reasons),
                            "SOURCE_URL":row["SOURCE_URL"]})
        else:
            usable.append(row)
    if not usable:
        return pd.DataFrame(columns=OUTPUT),pd.DataFrame(invalid)
    valid=pd.DataFrame(usable).sort_values(["INDEX_NAME","ISIN","EFFECTIVE_DATE","ANNOUNCEMENT_DATE"])
    intervals=[]
    review=[]
    for (index_name,isin),g in valid.groupby(["INDEX_NAME","ISIN"],sort=True):
        state=False
        start=None
        start_url=""
        last_date=None
        for _,event in g.iterrows():
            event_date=event["EFFECTIVE_DATE"]
            kind=event["EVENT_TYPE"]
            if last_date is not None and event_date==last_date:
                review.append({"ROW_INDEX":event.name,"INDEX_NAME":index_name,"ISIN":isin,
                               "EVENT_TYPE":kind,"REVIEW_REASON":"CONFLICTING_OR_DUPLICATE_EVENTS_ON_SAME_EFFECTIVE_DATE",
                               "SOURCE_URL":event["SOURCE_URL"]})
                continue
            if kind=="ADD":
                if state:
                    review.append({"ROW_INDEX":event.name,"INDEX_NAME":index_name,"ISIN":isin,
                                   "EVENT_TYPE":kind,"REVIEW_REASON":"ADD_WHILE_ALREADY_ACTIVE",
                                   "SOURCE_URL":event["SOURCE_URL"]})
                    continue
                state=True
                start=event_date
                start_url=event["SOURCE_URL"]
            else: # REMOVE
                if not state or start is None:
                    review.append({"ROW_INDEX":event.name,"INDEX_NAME":index_name,"ISIN":isin,
                                   "EVENT_TYPE":kind,"REVIEW_REASON":"REMOVAL_WITHOUT_VERIFIED_PRIOR_ADD",
                                   "SOURCE_URL":event["SOURCE_URL"]})
                    continue
                intervals.append({"INDEX_NAME":index_name,"ISIN":isin,
                                  "EFFECTIVE_FROM":start.date().isoformat(),
                                  "EFFECTIVE_TO":(event_date-pd.Timedelta(days=1)).date().isoformat(),
                                  "SOURCE_URL_FROM":start_url,"SOURCE_URL_TO":event["SOURCE_URL"],
                                  "STATUS":"VERIFIED_OFFICIAL_INTERVAL","REVIEW_REASON":""})
                state=False
                start=None
                start_url=""
            last_date=event_date
        if state and start is not None:
            intervals.append({"INDEX_NAME":index_name,"ISIN":isin,
                              "EFFECTIVE_FROM":start.date().isoformat(),"EFFECTIVE_TO":"",
                              "SOURCE_URL_FROM":start_url,"SOURCE_URL_TO":"",
                              "STATUS":"VERIFIED_OFFICIAL_OPEN_INTERVAL","REVIEW_REASON":""})
    return pd.DataFrame(intervals,columns=OUTPUT),pd.DataFrame(review+invalid)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input",required=True)
    ap.add_argument("--out",default="data/reference/historical_index_membership.csv")
    args=ap.parse_args()
    source=Path(args.input)
    events=pd.read_csv(source,dtype=str,keep_default_na=False)
    intervals,review=build_membership_intervals(events)
    out=Path(args.out);out.parent.mkdir(parents=True,exist_ok=True)
    intervals.to_csv(out,index=False)
    review.to_csv(out.with_name(out.stem+"_review.csv"),index=False)
    print({"intervals":len(intervals),"review_rows":len(review),"output":str(out)})
    return 0

if __name__=="__main__":
    raise SystemExit(main())
