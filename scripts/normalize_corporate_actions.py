#!/usr/bin/env python3
"""Normalize a user-downloaded official NSE corporate-actions CSV.

No network access is required. The original purpose text and source filename
are preserved; ambiguous or unsupported rows are retained in a review file.
"""
from __future__ import annotations
import argparse
import re
from pathlib import Path
import pandas as pd

ALIASES = {
    "SYMBOL":"symbol", "COMPANY NAME":"company_name", "COMPANY_NAME":"company_name",
    "SERIES":"series", "PURPOSE":"purpose_raw", "FACE VALUE":"face_value",
    "FACE_VALUE":"face_value", "EX-DATE":"ex_date", "EX_DATE":"ex_date",
    "RECORD DATE":"record_date", "RECORD_DATE":"record_date",
    "BOOK CLOSURE START DATE":"book_closure_start", "BOOK CLOSURE END DATE":"book_closure_end",
}
OUTPUT = ["exchange","symbol","series","isin","company_name","action_type","purpose_raw",
          "ex_date","record_date","book_closure_start","book_closure_end",
          "ratio_numerator","ratio_denominator","cash_amount","face_value_from",
          "face_value_to","source_file","review_status","review_reason"]


def classify(purpose: str) -> str:
    p = str(purpose or "").upper()
    if "DIVIDEND" in p: return "DIVIDEND"
    if "BONUS" in p: return "BONUS"
    if "SPLIT" in p or "SUB-DIVISION" in p or "SUB DIVISION" in p: return "SPLIT"
    if "RIGHTS" in p: return "RIGHTS"
    if "BUYBACK" in p or "BUY BACK" in p: return "BUYBACK"
    if "DEMERGER" in p or "DE-MERGER" in p: return "DEMERGER"
    if "MERGER" in p or "AMALGAMATION" in p: return "MERGER"
    if "CAPITAL REDUCTION" in p: return "CAPITAL_REDUCTION"
    return "OTHER"


def _ratio(purpose: str):
    match = re.search(r"(?:BONUS|RIGHTS)\s*(\d+)\s*[:/]\s*(\d+)", str(purpose), re.I)
    return (int(match.group(1)), int(match.group(2))) if match else (pd.NA, pd.NA)


def _face_values(purpose: str):
    p = str(purpose)
    match = re.search(r"FROM\s+(?:RS\.?|RE\.?)\s*(\d+(?:\.\d+)?)\s*/?-?\s*PER\s*SHARE\s+TO\s+(?:RS\.?|RE\.?)\s*(\d+(?:\.\d+)?)", p, re.I)
    return (float(match.group(1)), float(match.group(2))) if match else (pd.NA, pd.NA)


def _cash(purpose: str):
    match = re.search(r"(?:DIVIDEND).*?(?:RS\.?|RE\.?|₹)\s*(\d+(?:\.\d+)?)", str(purpose), re.I)
    return float(match.group(1)) if match else pd.NA


def normalize(source: pd.DataFrame, source_file: str = "") -> tuple[pd.DataFrame,pd.DataFrame]:
    frame=source.copy()
    frame.columns=[str(c).strip().upper().replace("_"," ") for c in frame.columns]
    frame=frame.rename(columns={c:ALIASES.get(c,c.lower().replace(" ","_")) for c in frame.columns})
    required={"symbol","series","purpose_raw","ex_date"}
    missing=required-set(frame.columns)
    if missing: raise ValueError(f"Corporate actions CSV missing columns: {sorted(missing)}")
    for col in ["company_name","face_value","record_date","book_closure_start","book_closure_end"]:
        if col not in frame: frame[col]=""
    rows=[]
    for _,r in frame.iterrows():
        purpose=str(r.get("purpose_raw","")).strip()
        kind=classify(purpose)
        num,den=_ratio(purpose)
        fv_from,fv_to=_face_values(purpose)
        ex=pd.to_datetime(r.get("ex_date"),errors="coerce",dayfirst=True)
        rec=pd.to_datetime(r.get("record_date"),errors="coerce",dayfirst=True)
        bc1=pd.to_datetime(r.get("book_closure_start"),errors="coerce",dayfirst=True)
        bc2=pd.to_datetime(r.get("book_closure_end"),errors="coerce",dayfirst=True)
        reason=[]
        if pd.isna(ex): reason.append("INVALID_OR_MISSING_EX_DATE")
        if kind=="OTHER": reason.append("UNCLASSIFIED_ACTION_PURPOSE")
        if kind in {"BONUS","RIGHTS"} and (pd.isna(num) or pd.isna(den)):
            reason.append("RATIO_NOT_PARSED")
        if kind=="SPLIT" and (pd.isna(fv_from) or pd.isna(fv_to)):
            reason.append("FACE_VALUE_RATIO_NOT_PARSED")
        rows.append({
            "exchange":"NSE","symbol":str(r.get("symbol","")).strip().upper(),
            "series":str(r.get("series","")).strip().upper(),"isin":"",
            "company_name":str(r.get("company_name","")).strip(),
            "action_type":kind,"purpose_raw":purpose,
            "ex_date":ex.strftime("%Y-%m-%d") if pd.notna(ex) else "",
            "record_date":rec.strftime("%Y-%m-%d") if pd.notna(rec) else "",
            "book_closure_start":bc1.strftime("%Y-%m-%d") if pd.notna(bc1) else "",
            "book_closure_end":bc2.strftime("%Y-%m-%d") if pd.notna(bc2) else "",
            "ratio_numerator":num,"ratio_denominator":den,"cash_amount":_cash(purpose),
            "face_value_from":fv_from,"face_value_to":fv_to,"source_file":source_file,
            "review_status":"REVIEW_REQUIRED" if reason else "PARSED",
            "review_reason":";".join(reason),
        })
    out=pd.DataFrame(rows,columns=OUTPUT)
    duplicates=out.duplicated(["exchange","symbol","series","ex_date","purpose_raw"],keep=False)
    out.loc[duplicates,"review_status"]="REVIEW_REQUIRED"
    out.loc[duplicates,"review_reason"]=out.loc[duplicates,"review_reason"].map(
        lambda x: ";".join(filter(None,[x,"POSSIBLE_DUPLICATE_EVENT"])))
    return out, out[out.review_status.eq("REVIEW_REQUIRED")].copy()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input",required=True)
    ap.add_argument("--out",default="data/phase2_history/corporate_actions_normalized.csv")
    args=ap.parse_args()
    src=Path(args.input)
    frame=pd.read_csv(src,dtype=str,keep_default_na=False)
    normalized,review=normalize(frame,src.name)
    out=Path(args.out);out.parent.mkdir(parents=True,exist_ok=True)
    normalized.to_csv(out,index=False)
    review.to_csv(out.with_name(out.stem+"_review.csv"),index=False)
    print(f"Normalized {len(normalized)} events; review required {len(review)}")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
