#!/usr/bin/env python3
"""Read-only validation of the public BSE CM UDiFF daily bhavcopy URL.

Downloads one requested date to memory, validates its schema and exact report
date, and prints a compact report. It never writes raw market data or imports
prices into the normalized store.
"""
from __future__ import annotations

import argparse
import io
import sys
from datetime import date
from pathlib import Path

# Support direct execution as `python scripts/validate_bse_bhavcopy_source.py`.
# In that mode Python places the scripts/ directory, not the repository root,
# on sys.path, so the sibling package import would otherwise fail.
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

import pandas as pd
import requests

from scripts.data_foundation import normalize_columns

BASE_URL = "https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{date}_F_0000.CSV"
REQUIRED = {
    "TRADE_DATE", "EXCHANGE_SECURITY_CODE", "ISIN", "SYMBOL", "SERIES",
    "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME",
}


def report_url(report_date: date) -> str:
    return BASE_URL.format(date=report_date.strftime("%Y%m%d"))


def validate_report_bytes(payload: bytes, expected_date: date):
    if not payload:
        raise ValueError("BSE response body is empty")
    try:
        raw = pd.read_csv(io.BytesIO(payload), dtype=str, keep_default_na=False)
    except Exception as exc:
        raise ValueError(f"BSE response is not a readable CSV: {exc}") from exc
    frame = normalize_columns(raw)
    missing = REQUIRED - set(frame.columns)
    if missing:
        raise ValueError(f"BSE UDiFF schema missing fields: {sorted(missing)}; received={list(raw.columns)}")
    dates = pd.to_datetime(frame["TRADE_DATE"], errors="coerce").dropna().dt.date
    if dates.empty or set(dates) != {expected_date}:
        raise ValueError(
            f"Report date mismatch: expected only {expected_date}, found {sorted(set(dates))[:5]}"
        )
    codes = frame["EXCHANGE_SECURITY_CODE"].astype(str).str.strip()
    isin = frame["ISIN"].astype(str).str.strip()
    close = pd.to_numeric(frame["CLOSE"], errors="coerce")
    usable = codes.ne("") & isin.ne("") & close.gt(0)
    duplicate_codes = int(codes[codes.ne("")].duplicated(keep=False).sum())
    summary = {
        "report_date": expected_date.isoformat(),
        "rows": int(len(frame)),
        "columns": list(raw.columns),
        "rows_with_code_isin_positive_close": int(usable.sum()),
        "rows_missing_code_or_isin_or_close": int((~usable).sum()),
        "duplicate_exchange_codes": duplicate_codes,
        "isin_coverage_pct": round(float(isin.ne("").mean() * 100), 2),
        "sample_exchange_code": str(codes[usable].iloc[0]) if usable.any() else None,
        "sample_isin": str(isin[usable].iloc[0]) if usable.any() else None,
    }
    if not usable.any():
        raise ValueError("No rows have a usable exchange code, ISIN and positive close")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, help="BSE report date YYYY-MM-DD")
    args = parser.parse_args()
    requested = date.fromisoformat(args.date)
    url = report_url(requested)
    response = requests.get(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
            "Accept": "text/csv,application/octet-stream,*/*",
            "Referer": "https://www.bseindia.com/",
        },
        timeout=45,
    )
    print(f"URL: {url}")
    print(f"HTTP status: {response.status_code}")
    response.raise_for_status()
    summary = validate_report_bytes(response.content, requested)
    print("BSE Main Board source candidate schema validation:")
    for key, value in summary.items():
        print(f"{key}: {value}")
    print("NOTE: This validates a raw exchange report only. Main Board filtering still requires a verified BSE security master.")
    print("NOTE: No raw data was saved and no normalized price store was changed.")


if __name__ == "__main__":
    main()
