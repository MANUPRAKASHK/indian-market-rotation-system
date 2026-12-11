#!/usr/bin/env python3
"""Check ambiguous NSE security-master codes across a short set of daily Bhavcopies.

Consumes the existing reconciliation artifact. Does not rebuild security masters,
assign IDs, mark listings verified, or import prices.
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

def _key(value):
    return re.sub(r"[^A-Z0-9]", "", str(value).strip().upper())


def _column(frame, *names):
    columns = {_key(col): col for col in frame.columns}
    for name in names:
        if _key(name) in columns:
            return columns[_key(name)]
    raise ValueError(f"Missing required field; expected {names}; got {list(frame.columns)}")


def _code(value):
    value = str(value).strip()
    return value[:-2] if value.endswith(".0") and value[:-2].isdigit() else value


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


BHAVCOPY_URL = (
    "https://nsearchives.nseindia.com/content/cm/"
    "BhavCopy_NSE_CM_0_0_0_{date}_F_0000.csv.zip"
)


def _daily_pairs(frame, expected_date):
    isin_col = _column(frame, "ISIN")
    code_col = _column(frame, "FinInstrmId")
    date_col = _column(frame, "TradDt")
    close_col = _column(frame, "ClsPric")
    raw_dates = frame[date_col].astype(str).str.strip()
    dates = pd.to_datetime(raw_dates, format="%Y-%m-%d", errors="coerce")
    if dates.isna().all():
        dates = pd.to_datetime(raw_dates, errors="coerce", dayfirst=True)
    expected = pd.to_datetime(expected_date, format="%Y%m%d")
    if dates.isna().all() or not dates.eq(expected).all():
        actual = sorted(dates.dropna().dt.strftime("%Y-%m-%d").unique().tolist())
        raise ValueError(f"NSE Bhavcopy date mismatch: expected {expected.date()}, found {actual[:10]}")
    codes = frame[code_col].map(_code)
    isins = frame[isin_col].astype(str).str.strip().str.upper()
    if codes.eq("").any() or isins.eq("").any():
        raise ValueError(f"NSE Bhavcopy {expected_date} has blank code or ISIN")
    if pd.to_numeric(frame[close_col], errors="coerce").isna().any():
        raise ValueError(f"NSE Bhavcopy {expected_date} has non-numeric close prices")
    return set(zip(codes, isins))


def validate_lookback(candidates, bhavcopies):
    required = ["BSE_SCRIP_CODE", "ISIN", "NSE_MATCH_COUNT", "NSE_IDENTITY_CANDIDATES_JSON"]
    for col in required:
        if col not in candidates.columns:
            raise ValueError(f"Candidate report missing required field: {col}")
    if not bhavcopies:
        raise ValueError("At least one dated NSE Bhavcopy is required")

    bse_counts = candidates.groupby("ISIN")["BSE_SCRIP_CODE"].transform("size")
    nse_counts = pd.to_numeric(candidates["NSE_MATCH_COUNT"], errors="coerce").fillna(0)
    # Isolate the 152 NSE ambiguity rows: one BSE candidate code for this ISIN,
    # but multiple distinct NSE symbol/name identities in the reference master.
    target = candidates[(bse_counts == 1) & (nse_counts > 1)].copy()

    observed_by_pair = {}
    daily_row_counts = {}
    for date, frame in bhavcopies.items():
        pairs = _daily_pairs(frame, date)
        daily_row_counts[date] = len(frame)
        for pair in pairs:
            observed_by_pair.setdefault(pair, set()).add(date)

    output = target.copy()
    output["NSE_LOOKBACK_DATES"] = ",".join(sorted(bhavcopies))
    output["NSE_CANDIDATE_CODES"] = ""
    output["NSE_CODES_OBSERVED"] = ""
    output["NSE_CODE_OBSERVED_DATES_JSON"] = "{}"
    output["NSE_MATCHED_IDENTITIES_JSON"] = "[]"
    output["NSE_IDENTITY_LOOKBACK_STATUS"] = ""

    for idx, row in output.iterrows():
        isin = str(row["ISIN"]).strip().upper()
        try:
            identities = json.loads(str(row["NSE_IDENTITY_CANDIDATES_JSON"]) or "[]")
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid NSE identity JSON for ISIN {isin}") from exc
        if not isinstance(identities, list):
            raise ValueError(f"NSE identity JSON must be a list for ISIN {isin}")

        candidate_codes = sorted({_code(item.get("CODE", "")) for item in identities
                                  if isinstance(item, dict) and _code(item.get("CODE", ""))})
        observed_dates = {
            code: sorted(observed_by_pair.get((code, isin), set()))
            for code in candidate_codes
            if observed_by_pair.get((code, isin))
        }
        observed_codes = sorted(observed_dates)
        matched = [item for item in identities
                   if isinstance(item, dict) and _code(item.get("CODE", "")) in observed_codes]
        if len(observed_codes) == 1:
            status = "ONE_NSE_CANDIDATE_CODE_OBSERVED_IN_LOOKBACK"
        elif len(observed_codes) > 1:
            status = "MULTIPLE_NSE_CANDIDATE_CODES_OBSERVED_IN_LOOKBACK"
        else:
            status = "NO_NSE_CANDIDATE_CODE_OBSERVED_IN_LOOKBACK"

        output.at[idx, "NSE_CANDIDATE_CODES"] = "|".join(candidate_codes)
        output.at[idx, "NSE_CODES_OBSERVED"] = "|".join(observed_codes)
        output.at[idx, "NSE_CODE_OBSERVED_DATES_JSON"] = json.dumps(observed_dates, separators=(",", ":"))
        output.at[idx, "NSE_MATCHED_IDENTITIES_JSON"] = json.dumps(matched, separators=(",", ":"))
        output.at[idx, "NSE_IDENTITY_LOOKBACK_STATUS"] = status

    summary = {
        "bhavcopy_dates": sorted(bhavcopies),
        "daily_bhavcopy_row_counts": daily_row_counts,
        "ambiguous_nse_candidate_rows": int(len(output)),
        "ambiguous_nse_isin_groups": int(output["ISIN"].nunique()),
        "unique_candidate_codes_observed": int(output["NSE_CODES_OBSERVED"].replace("", pd.NA).dropna().str.split("|").explode().nunique()),
        "lookback_status_counts": output["NSE_IDENTITY_LOOKBACK_STATUS"].value_counts().to_dict(),
        "scope": "Observed codes in selected daily Bhavcopies only; not a historical listing-effective-date determination.",
        "safety": "No SECURITY_ID/LISTING_ID assignment, no VERIFIED status, no price import.",
    }
    return output, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dates", required=True, help="Comma-separated NSE trading dates YYYYMMDD")
    parser.add_argument("--candidates", required=True, help="Existing reconciliation candidate CSV")
    parser.add_argument("--output-dir", default="reports/nse_identity_lookback")
    args = parser.parse_args()

    dates = [part.strip() for part in args.dates.split(",") if part.strip()]
    if not dates or len(set(dates)) != len(dates):
        raise ValueError("Provide one or more unique dates in --dates")
    candidates = pd.read_csv(args.candidates, dtype=str, keep_default_na=False)
    bhavcopies = {}
    headers = {"User-Agent": "Mozilla/5.0 Chrome/124 Safari/537.36",
               "Referer": "https://www.nseindia.com/"}
    for date in dates:
        response = requests.get(BHAVCOPY_URL.format(date=date), headers=headers, timeout=60)
        response.raise_for_status()
        bhavcopies[date] = parse_bhavcopy_zip(response.content)

    result, summary = validate_lookback(candidates, bhavcopies)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    result.to_csv(output / "nse_ambiguous_identity_multiday_validation.csv", index=False)
    pd.Series(summary).to_json(output / "nse_ambiguous_identity_multiday_summary.json", indent=2)
    print("NSE multi-session identity validation completed:")
    for key, value in summary.items():
        print(f"{key}: {value}")
    print(f"output_dir: {output}")
    print("Review-only: no IDs assigned and no prices imported.")


if __name__ == "__main__":
    main()
