#!/usr/bin/env python3
"""Resolve blank historical ISINs only through an exact, dated official crosswalk."""
from __future__ import annotations
import pandas as pd

MAP_REQUIRED={"SYMBOL","SERIES","ISIN","VALID_FROM","VALID_TO","SOURCE_URL","VERIFICATION_STATUS"}
DAILY_REQUIRED={"DATE","SYMBOL","SERIES","ISIN"}


def validate_symbol_map(mapping: pd.DataFrame) -> pd.DataFrame:
    missing=MAP_REQUIRED-set(mapping.columns)
    if missing: raise ValueError(f"Symbol map missing columns: {sorted(missing)}")
    m=mapping.copy()
    for c in ["SYMBOL","SERIES","ISIN","SOURCE_URL","VERIFICATION_STATUS"]:
        m[c]=m[c].fillna("").astype(str).str.strip()
    m["SYMBOL"]=m["SYMBOL"].str.upper()
    m["SERIES"]=m["SERIES"].str.upper()
    m["ISIN"]=m["ISIN"].str.upper()
    m["VALID_FROM"]=pd.to_datetime(m["VALID_FROM"],errors="coerce")
    m["VALID_TO"]=pd.to_datetime(m["VALID_TO"],errors="coerce")
    if (m["SYMBOL"]=="").any() or (m["SERIES"]=="").any(): raise ValueError("SYMBOL and SERIES are required")
    if not m["ISIN"].str.fullmatch(r"[A-Z0-9]{12}").all(): raise ValueError("Every mapped ISIN must be 12 alphanumeric characters")
    if m["VALID_FROM"].isna().any(): raise ValueError("VALID_FROM is mandatory")
    if (m["VALID_TO"].notna() & (m["VALID_TO"]<m["VALID_FROM"])).any(): raise ValueError("VALID_TO cannot precede VALID_FROM")
    if (~m["VERIFICATION_STATUS"].eq("VERIFIED_OFFICIAL")).any(): raise ValueError("Only VERIFIED_OFFICIAL symbol mappings may be applied")
    if m["SOURCE_URL"].eq("").any(): raise ValueError("SOURCE_URL is required")
    m=m.sort_values(["SYMBOL","SERIES","VALID_FROM"]).reset_index(drop=True)
    for key,g in m.groupby(["SYMBOL","SERIES"],sort=False):
        prior_end=None
        for _,row in g.iterrows():
            if prior_end is None:
                pass
            elif pd.isna(prior_end) or row["VALID_FROM"]<=prior_end:
                raise ValueError(f"Overlapping dated symbol mapping intervals for {key}")
            prior_end=row["VALID_TO"]
    return m


def resolve_historical_isins(daily: pd.DataFrame,mapping: pd.DataFrame)->pd.DataFrame:
    missing=DAILY_REQUIRED-set(daily.columns)
    if missing: raise ValueError(f"Daily history missing columns: {sorted(missing)}")
    m=validate_symbol_map(mapping)
    d=daily.copy()
    d["DATE"]=pd.to_datetime(d["DATE"],errors="coerce")
    d["SYMBOL"]=d["SYMBOL"].fillna("").astype(str).str.strip().str.upper()
    d["SERIES"]=d["SERIES"].fillna("").astype(str).str.strip().str.upper()
    d["ISIN"]=d["ISIN"].fillna("").astype(str).str.strip().str.upper()
    d["_ROW_ID"]=range(len(d))
    candidates=d.merge(m,on=["SYMBOL","SERIES"],how="left",suffixes=("","_MAP"))
    candidates=candidates[candidates["DATE"].notna() & candidates["VALID_FROM"].notna()
                          & candidates["DATE"].ge(candidates["VALID_FROM"])
                          & (candidates["VALID_TO"].isna() | candidates["DATE"].le(candidates["VALID_TO"]))]
    if candidates["_ROW_ID"].duplicated().any(): raise ValueError("A daily record matched multiple ISIN intervals")
    lookup=candidates.set_index("_ROW_ID")["ISIN_MAP"].to_dict()
    statuses=[]
    resolved=[]
    for _,row in d.iterrows():
        rid=row["_ROW_ID"]
        mapped=lookup.get(rid,"")
        original=row["ISIN"]
        if original:
            resolved.append(original)
            statuses.append("SOURCE_ISIN_PRESERVED" if not mapped or mapped==original else "IDENTITY_CONFLICT_REVIEW")
        elif mapped:
            resolved.append(mapped);statuses.append("RESOLVED_FROM_DATED_MAP")
        else:
            resolved.append("");statuses.append("UNRESOLVED")
    d["ISIN_RESOLVED"]=resolved
    d["ISIN_RESOLUTION_STATUS"]=statuses
    return d.drop(columns=["_ROW_ID"])
