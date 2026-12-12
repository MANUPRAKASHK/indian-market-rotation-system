#!/usr/bin/env python3
"""Read-only validation of the official BSE equity Scrip Master ZIP/CSV.

The source is inspected in memory. The current UDiFF fields are normalised to
exchange-code, symbol, name, ISIN, security type, series, status and segment.
This validator does NOT infer Main Board membership from series/group.
"""
from __future__ import annotations

import argparse
import io
import zipfile
from collections import Counter

import pandas as pd
import requests

DEFAULT_URL = "https://www.bseindia.com/downloads/Help/file/scrip.zip"
ALIASES = {
    "SCRIP_CODE": {"SCRIP_CODE", "SCRIPCODE", "SECURITY_CODE", "FININSTRMID"},
    "INSTRUMENT_CODE": {"INSTRUMENT_CODE", "INSTRUMENTCODE", "SYMBOL", "TCKRSYMB"},
    "GROUP_NAME": {"GROUP_NAME", "GROUPNAME", "GROUP"},
    "SERIES": {"SERIES", "SCTYSRS"},
    "SCRIP_NAME": {"SCRIP_NAME", "SCRIPNAME", "SECURITY_NAME", "FININSTRMNM"},
    "ISIN_CODE": {"ISIN_CODE", "ISINCODE", "ISIN"},
    "SECURITY_TYPE_FLAG": {"SECURITY_TYPE_FLAG", "SECURITYTYPEFLAG", "SECURITY_TYPE", "SCTYTPFLG"},
    "INSTRUMENT_TYPE": {"INSTRUMENT_TYPE", "INSTRUMENTTYPE", "INSTRMTP"},
    "FINANCIAL_INSTRUMENT_TYPE": {"FINANCIAL_INSTRUMENT_TYPE", "FININSTRMTP"},
    "INSTRUMENT_STATUS_FLAG": {"INSTRUMENT_STATUS_FLAG", "INSTRUMENTSTATUSFLAG", "STATUS", "SCTYSTSNRMLMKT"},
    "SEGMENT": {"SEGMENT", "SGMT"},
    "LISTING_DATE": {"LISTING_DATE", "LISTINGDATE", "LISTGDT"},
    "REMOVAL_DATE": {"REMOVAL_DATE", "REMOVALDATE", "RMVLDT"},
    "EXCHANGE": {"EXCHANGE", "XCHG"},
}
REQUIRED = {"SCRIP_CODE", "INSTRUMENT_CODE", "SCRIP_NAME", "ISIN_CODE", "SECURITY_TYPE_FLAG"}


def _key(value: str) -> str:
    return "".join(ch for ch in str(value).strip().upper() if ch.isalnum() or ch == "_").replace("__", "_")


def _normalise(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    mapping = {}
    for column in frame.columns:
        key = _key(column)
        for target, aliases in ALIASES.items():
            if key in aliases:
                mapping[column] = target
                break
    return frame.rename(columns=mapping)


def _parse_csv(payload: bytes, label: str):
    try:
        raw = pd.read_csv(io.BytesIO(payload), dtype=str, keep_default_na=False)
    except Exception as exc:
        raise ValueError(f"{label}: cannot parse as CSV: {exc}") from exc
    frame = _normalise(raw)
    missing = REQUIRED - set(frame.columns)
    if missing:
        raise ValueError(f"{label}: missing required fields {sorted(missing)}; got {list(raw.columns)}")
    return raw, frame


def validate_master_bytes(payload: bytes) -> dict:
    if not payload:
        raise ValueError("BSE Scrip Master response is empty")
    candidates = []
    if zipfile.is_zipfile(io.BytesIO(payload)):
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            members = [name for name in archive.namelist()
                       if not name.endswith("/") and name.lower().endswith((".csv", ".txt"))]
            if not members:
                raise ValueError("BSE Scrip Master ZIP contains no CSV/TXT member")
            errors = []
            for name in members:
                try:
                    raw, frame = _parse_csv(archive.read(name), name)
                    candidates.append((name, raw, frame))
                except ValueError as exc:
                    errors.append(str(exc))
            if not candidates:
                raise ValueError("No parseable Scrip Master CSV/TXT member: " + " | ".join(errors[:3]))
    else:
        raw, frame = _parse_csv(payload, "response")
        candidates.append(("response", raw, frame))

    if len(candidates) != 1:
        raise ValueError(f"Expected exactly one identifiable Scrip Master table, found {len(candidates)}")
    member, raw, frame = candidates[0]
    code = frame["SCRIP_CODE"].astype(str).str.strip()
    isin = frame["ISIN_CODE"].astype(str).str.strip().str.upper()
    security_type = frame["SECURITY_TYPE_FLAG"].astype(str).str.strip().str.upper()
    valid_codes = code.ne("") & code.str.fullmatch(r"\d+").fillna(False)
    valid_isin = isin.str.fullmatch(r"INE[A-Z0-9]{9}").fillna(False)
    equity = security_type.eq("EQ")
    series = frame.get("SERIES", pd.Series("", index=frame.index)).astype(str).str.strip().str.upper()
    sme_series = {"M", "MT", "MS", "TS"}
    equity_sme_series = equity & series.isin(sme_series)
    equity_unknown_series = equity & series.eq("")
    equity_mainboard_candidates = equity & ~series.isin(sme_series) & series.ne("")
    duplicate_codes = int(code[code.ne("")].duplicated(keep=False).sum())
    def counts(column):
        if column not in frame:
            return {}
        values = frame[column].astype(str).str.strip().str.upper()
        return dict(Counter(values[values.ne("")]))
    summary = {
        "member": member,
        "rows": int(len(frame)),
        "columns": list(raw.columns),
        "rows_with_numeric_scrip_code": int(valid_codes.sum()),
        "rows_with_valid_12_character_isin": int(valid_isin.sum()),
        "rows_missing_or_invalid_code": int((~valid_codes).sum()),
        "rows_missing_or_invalid_isin": int((~valid_isin).sum()),
        "equity_security_rows": int(equity.sum()),
        "equity_rows_with_valid_isin": int((equity & valid_isin).sum()),
        "equity_rows_missing_or_invalid_isin": int((equity & ~valid_isin).sum()),
        "equity_rows_with_numeric_scrip_code": int((equity & valid_codes).sum()),
        "equity_series_counts": dict(Counter(series[equity & series.ne("")])),
        "equity_rows_in_bse_sme_series_codes_m_mt_ms_ts": int(equity_sme_series.sum()),
        "equity_sme_series_rows_with_valid_isin": int((equity_sme_series & valid_isin).sum()),
        "equity_rows_outside_bse_sme_series_codes": int(equity_mainboard_candidates.sum()),
        "equity_mainboard_candidates_with_valid_isin": int((equity_mainboard_candidates & valid_isin).sum()),
        "equity_mainboard_candidates_missing_or_invalid_isin": int((equity_mainboard_candidates & ~valid_isin).sum()),
        "equity_rows_without_series": int(equity_unknown_series.sum()),
        "segment_screen_rule": "M/MT/MS/TS excluded as SME-series candidates; other EQ series are Main Board candidates only, not verified listings",
        "duplicate_scrip_code_rows": duplicate_codes,
        "security_type_counts": counts("SECURITY_TYPE_FLAG"),
        "settlement_group_counts": counts("GROUP_NAME"),
        "series_counts": counts("SERIES"),
        "instrument_type_counts": counts("INSTRUMENT_TYPE"),
        "financial_instrument_type_counts": counts("FINANCIAL_INSTRUMENT_TYPE"),
        "normal_market_status_counts": counts("INSTRUMENT_STATUS_FLAG"),
        "segment_counts": counts("SEGMENT"),
        "exchange_counts": counts("EXCHANGE"),
    }
    if not valid_codes.any():
        raise ValueError("No numeric BSE Scrip Codes found")
    if duplicate_codes:
        raise ValueError(f"Duplicate Scrip Code rows detected: {duplicate_codes}")
    if not valid_isin.any():
        raise ValueError("No valid 12-character ISIN values found")
    if not security_type.eq("EQ").any():
        raise ValueError("No EQ security type rows found")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL, help="BSE Scrip Master ZIP/CSV URL")
    args = parser.parse_args()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
        "Accept": "application/zip,application/octet-stream,text/csv,*/*",
        "Referer": "https://www.bseindia.com/",
    }
    response = requests.get(args.url, headers=headers, timeout=60)
    print(f"URL: {args.url}")
    print(f"HTTP status: {response.status_code}")
    response.raise_for_status()
    summary = validate_master_bytes(response.content)
    print("BSE Scrip Master structural validation:")
    for key, value in summary.items():
        print(f"{key}: {value}")
    print("CLASSIFICATION: NOT ASSIGNED. Series/settlement group is not a positive Main Board/SME classifier.")
    print("No SME exclusions, verified listings, security IDs, or price records were created.")
    print("No downloaded bytes were saved to disk.")


if __name__ == "__main__":
    main()
