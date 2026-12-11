#!/usr/bin/env python3
"""Cross-check BSE candidate scrip codes against one official daily UDiFF Bhavcopy.

This is a focused, read-only current-session check. It does not assign IDs,
change the security master, or import prices.
"""
from __future__ import annotations

import argparse
import io
import re
from pathlib import Path

import pandas as pd
import requests

BHAVCOPY_URL = (
    "https://www.bseindia.com/download/BhavCopy/Equity/"
    "BhavCopy_BSE_CM_0_0_0_{date}_F_0000.CSV"
)


def key(value: object) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value).strip().upper())


def code(value: object) -> str:
    value = str(value).strip()
    if value.endswith(".0") and value[:-2].isdigit():
        value = value[:-2]
    return value


def find_column(frame: pd.DataFrame, *names: str) -> str:
    by_key = {key(c): c for c in frame.columns}
    for name in names:
        if key(name) in by_key:
            return by_key[key(name)]
    raise ValueError(f"Missing required field; expected one of {names}; got {list(frame.columns)}")


def validate(candidates: pd.DataFrame, bhavcopy: pd.DataFrame, expected_date: str):
    isin_col = find_column(bhavcopy, "ISIN")
    code_col = find_column(bhavcopy, "FinInstrmId", "ScripCode", "Scrip Code")
    date_col = find_column(bhavcopy, "TradDt", "TradingDate", "DATE")
    close_col = find_column(bhavcopy, "ClsPric", "Close", "CLOSE")
    bse_code_col = find_column(candidates, "BSE_SCRIP_CODE")
    candidate_isin_col = find_column(candidates, "ISIN")

    bh = bhavcopy.copy()
    bh["__CODE"] = bh[code_col].map(code)
    bh["__ISIN"] = bh[isin_col].astype(str).str.strip().str.upper()
    raw_dates = bh[date_col].astype(str).str.strip()
    dates = pd.Series(pd.NaT, index=bh.index, dtype="datetime64[ns]")
    # Parse ISO dates first. Passing ISO YYYY-MM-DD through dayfirst=True can
    # silently reverse month/day (e.g. 2026-12-10 -> 2026-10-12).
    iso_mask = raw_dates.str.fullmatch(r"\\d{4}-\\d{2}-\\d{2}")
    dates.loc[iso_mask] = pd.to_datetime(
        raw_dates.loc[iso_mask], format="%Y-%m-%d", errors="coerce"
    )
    dates.loc[~iso_mask] = pd.to_datetime(
        raw_dates.loc[~iso_mask], errors="coerce", dayfirst=True
    )
    expected = pd.to_datetime(expected_date, format="%Y%m%d")
    if dates.isna().all() or not dates.eq(expected).all():
        actual = sorted(dates.dropna().dt.strftime("%Y-%m-%d").unique().tolist())
        raise ValueError(f"Bhavcopy date mismatch: expected {expected.date()}, found {actual[:10]}")
    if bh["__CODE"].eq("").any() or bh["__ISIN"].eq("").any():
        raise ValueError("Bhavcopy contains blank code or ISIN values")
    if bh.duplicated(["__CODE"]).any():
        dupes = bh.loc[bh.duplicated(["__CODE"], keep=False), "__CODE"].head(10).tolist()
        raise ValueError(f"Bhavcopy contains duplicate exchange codes: {dupes}")

    close_values = pd.to_numeric(bh[close_col], errors="coerce")
    if close_values.isna().any():
        raise ValueError("Bhavcopy contains non-numeric close prices")

    rows_by_isin = {
        isin: set(group["__CODE"].tolist())
        for isin, group in bh.groupby("__ISIN", sort=False)
    }
    out = candidates.copy()
    out["BHAVCOPY_DATE"] = expected.strftime("%Y-%m-%d")
    out["BHAVCOPY_CODE_MATCH"] = False
    out["BHAVCOPY_CODES_FOR_ISIN"] = ""
    out["CODE_VALIDATION_STATUS"] = ""

    for idx, row in out.iterrows():
        isin = str(row[candidate_isin_col]).strip().upper()
        candidate_code = code(row[bse_code_col])
        daily_codes = rows_by_isin.get(isin, set())
        out.at[idx, "BHAVCOPY_CODES_FOR_ISIN"] = "|".join(sorted(daily_codes))
        matched = candidate_code in daily_codes
        out.at[idx, "BHAVCOPY_CODE_MATCH"] = matched
        out.at[idx, "CODE_VALIDATION_STATUS"] = (
            "CODE_AND_ISIN_PRESENT_IN_BHAVCOPY" if matched
            else "CODE_NOT_PRESENT_FOR_ISIN_IN_BHAVCOPY"
        )

    # Classify duplicate candidate ISIN groups using the independent daily file.
    out["DUPLICATE_ISIN_GROUP_STATUS"] = ""
    counts = out[candidate_isin_col].astype(str).str.upper().value_counts()
    for isin, count in counts[counts > 1].items():
        mask = out[candidate_isin_col].astype(str).str.upper().eq(isin)
        group = out.loc[mask]
        candidate_codes = {code(v) for v in group[bse_code_col]}
        daily_codes = rows_by_isin.get(isin, set())
        overlap = candidate_codes & daily_codes
        if len(overlap) == 1:
            status = "ONE_CANDIDATE_CODE_CONFIRMED_IN_CURRENT_BHAVCOPY"
        elif len(overlap) > 1:
            status = "MULTIPLE_CANDIDATE_CODES_PRESENT_IN_CURRENT_BHAVCOPY"
        elif daily_codes:
            status = "BHAVCOPY_HAS_ISIN_BUT_NOT_CANDIDATE_CODE"
        else:
            status = "NO_CANDIDATE_CODE_FOR_ISIN_IN_CURRENT_BHAVCOPY"
        out.loc[mask, "DUPLICATE_ISIN_GROUP_STATUS"] = status

    summary = {
        "bhavcopy_date": expected.strftime("%Y-%m-%d"),
        "bhavcopy_rows": int(len(bh)),
        "bhavcopy_unique_isins": int(bh["__ISIN"].nunique()),
        "bhavcopy_unique_codes": int(bh["__CODE"].nunique()),
        "candidate_rows": int(len(out)),
        "candidate_codes_present_for_isin": int(out["BHAVCOPY_CODE_MATCH"].sum()),
        "candidate_codes_not_present_for_isin": int((~out["BHAVCOPY_CODE_MATCH"]).sum()),
        "duplicate_isin_groups": int((counts > 1).sum()),
        "duplicate_group_status_counts": (
            out.loc[out["DUPLICATE_ISIN_GROUP_STATUS"].ne("")]
            .groupby([candidate_isin_col, "DUPLICATE_ISIN_GROUP_STATUS"])
            .size().reset_index()
            ["DUPLICATE_ISIN_GROUP_STATUS"].value_counts().to_dict()
        ),
        "scope": "Current-session cross-check only; no historical effective-date conclusion.",
        "safety": "No SECURITY_ID/LISTING_ID assignment, no VERIFIED status, no price import.",
    }
    return out, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, help="BSE Bhavcopy date YYYYMMDD")
    parser.add_argument("--candidates", required=True, help="Existing reconciliation candidate CSV")
    parser.add_argument("--output-dir", default="reports/security_master_reconciliation")
    parser.add_argument("--url", default="")
    args = parser.parse_args()

    source = args.url or BHAVCOPY_URL.format(date=args.date)
    response = requests.get(
        source,
        headers={"User-Agent": "Mozilla/5.0 Chrome/124 Safari/537.36",
                 "Referer": "https://www.bseindia.com/"},
        timeout=60,
    )
    response.raise_for_status()
    if not response.content:
        raise ValueError("BSE Bhavcopy response is empty")
    bhavcopy = pd.read_csv(io.BytesIO(response.content), dtype=str, keep_default_na=False)
    candidates = pd.read_csv(args.candidates, dtype=str, keep_default_na=False)
    result, summary = validate(candidates, bhavcopy, args.date)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    result.to_csv(output / "bse_candidate_bhavcopy_code_validation.csv", index=False)
    pd.Series(summary).to_json(output / "bhavcopy_code_validation_summary.json", indent=2)
    print("BSE current-session candidate code validation completed:")
    for name, value in summary.items():
        print(f"{name}: {value}")
    print(f"output_dir: {output}")
    print("Review-only: no IDs assigned and no prices imported.")


if __name__ == "__main__":
    main()
