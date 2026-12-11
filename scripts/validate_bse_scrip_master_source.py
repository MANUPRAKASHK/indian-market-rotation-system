#!/usr/bin/env python3
"""Read-only validation of the official BSE equity Scrip Master ZIP/CSV.

The source is inspected in memory. This validator checks identity/reference
fields and reports settlement-group/security-type/status distributions. It
does NOT infer Main Board membership from settlement group and never writes a
security master or price data.
"""
from __future__ import annotations

import argparse
import io
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import requests

DEFAULT_URL = "https://www.bseindia.com/downloads/Help/file/scrip.zip"
ALIASES = {
    "SCRIP_CODE": {"SCRIP_CODE", "SCRIPCODE", "SECURITY_CODE"},
    "INSTRUMENT_CODE": {"INSTRUMENT_CODE", "INSTRUMENTCODE", "SYMBOL"},
    "GROUP_NAME": {"GROUP_NAME", "GROUPNAME", "GROUP"},
    "SCRIP_NAME": {"SCRIP_NAME", "SCRIPNAME", "SECURITY_NAME"},
    "ISIN_CODE": {"ISIN_CODE", "ISINCODE", "ISIN"},
    "SECURITY_TYPE_FLAG": {"SECURITY_TYPE_FLAG", "SECURITYTYPEFLAG", "SECURITY_TYPE"},
    "INSTRUMENT_TYPE": {"INSTRUMENT_TYPE", "INSTRUMENTTYPE"},
    "INSTRUMENT_STATUS_FLAG": {"INSTRUMENT_STATUS_FLAG", "INSTRUMENTSTATUSFLAG", "STATUS"},
}
REQUIRED = {"SCRIP_CODE", "INSTRUMENT_CODE", "GROUP_NAME", "SCRIP_NAME", "ISIN_CODE", "SECURITY_TYPE_FLAG"}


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
    group = frame["GROUP_NAME"].astype(str).str.strip().str.upper()
    valid_codes = code.ne("") & code.str.fullmatch(r"\d+").fillna(False)
    valid_isin = isin.str.fullmatch(r"INE[A-Z0-9]{9,12}").fillna(False)
    duplicate_codes = int(code[code.ne("")].duplicated(keep=False).sum())
    summary = {
        "member": member,
        "rows": int(len(frame)),
        "columns": list(raw.columns),
        "rows_with_numeric_scrip_code": int(valid_codes.sum()),
        "rows_with_isin_format": int(valid_isin.sum()),
        "rows_missing_or_invalid_code": int((~valid_codes).sum()),
        "rows_missing_or_invalid_isin": int((~valid_isin).sum()),
        "duplicate_scrip_code_rows": duplicate_codes,
        "security_type_counts": dict(Counter(security_type[security_type.ne("")])),
        "settlement_group_counts": dict(Counter(group[group.ne("")])),
        "instrument_type_counts": dict(Counter(frame.get("INSTRUMENT_TYPE", pd.Series(dtype=str)).astype(str).str.upper())),
        "instrument_status_counts": dict(Counter(frame.get("INSTRUMENT_STATUS_FLAG", pd.Series(dtype=str)).astype(str).str.upper())),
    }
    if not valid_codes.any():
        raise ValueError("No numeric BSE Scrip Codes found")
    if duplicate_codes:
        raise ValueError(f"Duplicate Scrip Code rows detected: {duplicate_codes}")
    if not valid_isin.any():
        raise ValueError("No valid-looking ISIN values found")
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
    print("CLASSIFICATION: NOT ASSIGNED. Group Name is a settlement group, not a Main Board/SME flag.")
    print("No SME exclusions, verified listings, security IDs, or price records were created.")
    print("No downloaded bytes were saved to disk.")


if __name__ == "__main__":
    main()
