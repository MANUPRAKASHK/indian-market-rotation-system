#!/usr/bin/env python3
"""Validate ambiguous NSE ISIN identities against one official NSE daily UDiFF Bhavcopy.

Read-only review step: no security/listing IDs and no price import.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import zipfile
from pathlib import Path

import pandas as pd
import requests

BHAVCOPY_URL = (
    "https://nsearchives.nseindia.com/content/cm/"
    "BhavCopy_NSE_CM_0_0_0_{date}_F_0000.csv.zip"
)


def _key(value):
    return re.sub(r"[^A-Z0-9]", "", str(value).strip().upper())


def _code(value):
    value = str(value).strip()
    return value[:-2] if value.endswith(".0") and value[:-2].isdigit() else value


def _column(frame, *names):
    by_key = {_key(col): col for col in frame.columns}
    for name in names:
        if _key(name) in by_key:
            return by_key[_key(name)]
    raise ValueError(f"Missing required field; expected one of {names}; found {list(frame.columns)}")


def parse_bhavcopy_zip(payload):
    stream = io.BytesIO(payload)
    if not zipfile.is_zipfile(stream):
        raise ValueError("NSE Bhavcopy response is not a ZIP archive")
    with zipfile.ZipFile(stream) as archive:
        members = [name for name in archive.namelist()
                   if name.lower().endswith(".csv") and not name.endswith("/")]
        if len(members) != 1:
            raise ValueError(f"Expected exactly one CSV in NSE Bhavcopy ZIP; found {members[:10]}")
        return pd.read_csv(io.BytesIO(archive.read(members[0])), dtype=str, keep_default_na=False)


def validate(candidates, bhavcopy, expected_date):
    isin_col = _column(bhavcopy, "ISIN")
    code_col = _column(bhavcopy, "FinInstrmId")
    date_col = _column(bhavcopy, "TradDt")
    close_col = _column(bhavcopy, "ClsPric")
    candidate_isin_col = _column(candidates, "ISIN")
    details_col = _column(candidates, "NSE_IDENTITY_CANDIDATES_JSON")
    count_col = _column(candidates, "NSE_MATCH_COUNT")

    daily = bhavcopy.copy()
    daily["__CODE"] = daily[code_col].map(_code)
    daily["__ISIN"] = daily[isin_col].astype(str).str.strip().str.upper()
    raw_dates = daily[date_col].astype(str).str.strip()
    dates = pd.Series(pd.NaT, index=daily.index, dtype="datetime64[ns]")
    iso_mask = raw_dates.str.fullmatch(r"\d{4}-\d{2}-\d{2}")
    dates.loc[iso_mask] = pd.to_datetime(raw_dates.loc[iso_mask], format="%Y-%m-%d", errors="coerce")
    dates.loc[~iso_mask] = pd.to_datetime(raw_dates.loc[~iso_mask], errors="coerce", dayfirst=True)
    expected = pd.to_datetime(expected_date, format="%Y%m%d")
    if dates.isna().all() or not dates.eq(expected).all():
        actual = sorted(dates.dropna().dt.strftime("%Y-%m-%d").unique().tolist())
        raise ValueError(f"NSE Bhavcopy date mismatch: expected {expected.date()}, found {actual[:10]}")
    if daily["__CODE"].eq("").any() or daily["__ISIN"].eq("").any():
        raise ValueError("NSE Bhavcopy contains blank code or ISIN values")
    if daily.duplicated(["__CODE", "__ISIN"]).any():
        raise ValueError("NSE Bhavcopy contains duplicate code/ISIN pairs")
    if pd.to_numeric(daily[close_col], errors="coerce").isna().any():
        raise ValueError("NSE Bhavcopy contains non-numeric close prices")

    daily_pairs = set(zip(daily["__CODE"], daily["__ISIN"]))
    daily_isins = set(daily["__ISIN"])
    out = candidates.copy()
    out["NSE_BHAVCOPY_DATE"] = expected.strftime("%Y-%m-%d")
    out["NSE_BHAVCOPY_MATCHED_CODES"] = ""
    out["NSE_BHAVCOPY_MATCHED_IDENTITIES_JSON"] = "[]"
    out["NSE_CODE_VALIDATION_STATUS"] = "NOT_AMBIGUOUS_NSE_IDENTITY"
    out["NSE_DUPLICATE_GROUP_STATUS"] = ""

    groups = {}
    for isin, group in out.groupby(candidate_isin_col, sort=False):
        if not (pd.to_numeric(group[count_col], errors="coerce").fillna(0) > 1).any():
            continue
        try:
            details = json.loads(str(group.iloc[0][details_col]) or "[]")
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid NSE identity candidate JSON for ISIN {isin}") from exc
        if not isinstance(details, list):
            raise ValueError(f"NSE identity candidate JSON must be a list for ISIN {isin}")
        matched = []
        for item in details:
            if not isinstance(item, dict):
                continue
            candidate_code = _code(item.get("CODE", ""))
            candidate_isin = str(isin).strip().upper()
            if candidate_code and (candidate_code, candidate_isin) in daily_pairs:
                matched.append(item)
        matched_codes = sorted({_code(item.get("CODE", "")) for item in matched})
        isin_key = str(isin).strip().upper()
        if len(matched_codes) == 1:
            status = "ONE_NSE_CANDIDATE_CODE_CONFIRMED_IN_CURRENT_BHAVCOPY"
        elif len(matched_codes) > 1:
            status = "MULTIPLE_NSE_CANDIDATE_CODES_PRESENT_IN_CURRENT_BHAVCOPY"
        elif isin_key in daily_isins:
            status = "BHAVCOPY_HAS_ISIN_BUT_NOT_NSE_CANDIDATE_CODE"
        else:
            status = "NO_NSE_CANDIDATE_CODE_FOR_ISIN_IN_CURRENT_BHAVCOPY"
        groups[isin_key] = (status, matched_codes, matched)

    for idx, row in out.iterrows():
        isin = str(row[candidate_isin_col]).strip().upper()
        if isin not in groups:
            continue
        status, matched_codes, matched = groups[isin]
        out.at[idx, "NSE_BHAVCOPY_MATCHED_CODES"] = "|".join(matched_codes)
        out.at[idx, "NSE_BHAVCOPY_MATCHED_IDENTITIES_JSON"] = json.dumps(matched, separators=(",", ":"))
        out.at[idx, "NSE_CODE_VALIDATION_STATUS"] = status
        out.at[idx, "NSE_DUPLICATE_GROUP_STATUS"] = status

    ambiguous = out[out["NSE_DUPLICATE_GROUP_STATUS"].ne("")]
    group_status = ambiguous[[candidate_isin_col, "NSE_DUPLICATE_GROUP_STATUS"]].drop_duplicates()
    summary = {
        "bhavcopy_date": expected.strftime("%Y-%m-%d"),
        "bhavcopy_rows": int(len(daily)),
        "bhavcopy_unique_isins": int(daily["__ISIN"].nunique()),
        "ambiguous_nse_isin_groups": int(ambiguous[candidate_isin_col].nunique()),
        "ambiguous_bse_candidate_rows": int(len(ambiguous)),
        "duplicate_group_status_counts": group_status["NSE_DUPLICATE_GROUP_STATUS"].value_counts().to_dict(),
        "scope": "Current-session identity/code check only; no historical effective-date conclusion.",
        "safety": "No SECURITY_ID/LISTING_ID assignment, no VERIFIED status, no price import.",
    }
    return out, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, help="NSE Bhavcopy date YYYYMMDD")
    parser.add_argument("--candidates", required=True, help="Existing BSE/NSE reconciliation CSV")
    parser.add_argument("--output-dir", default="reports/security_master_reconciliation")
    parser.add_argument("--url", default="")
    args = parser.parse_args()
    url = args.url or BHAVCOPY_URL.format(date=args.date)
    response = requests.get(
        url,
        headers={"User-Agent": "Mozilla/5.0 Chrome/124 Safari/537.36",
                 "Referer": "https://www.nseindia.com/"},
        timeout=60,
    )
    response.raise_for_status()
    bhavcopy = parse_bhavcopy_zip(response.content)
    candidates = pd.read_csv(args.candidates, dtype=str, keep_default_na=False)
    result, summary = validate(candidates, bhavcopy, args.date)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    result.to_csv(output / "nse_candidate_bhavcopy_code_validation.csv", index=False)
    pd.Series(summary).to_json(output / "nse_bhavcopy_code_validation_summary.json", indent=2)
    print("NSE current-session identity/code validation completed:")
    for name, value in summary.items():
        print(f"{name}: {value}")
    print(f"output_dir: {output}")
    print("Review-only: no IDs assigned and no prices imported.")


if __name__ == "__main__":
    main()
