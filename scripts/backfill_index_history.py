#!/usr/bin/env python3
"""Backfill official NSE PR index packs into the existing index history.

The index history is separate from equity EOD. Every archive is retained with
its SHA-256; the embedded PD member date is checked before import. Missing
weekdays are recorded and never filled or relabelled.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts import index_daily as ix
from scripts import update_bhav as ub

DEFAULT_START = date(2025, 11, 1)
DEFAULT_END = date(2026, 12, 10)
INDEX_PATH = ROOT / "data/index_master.csv"
RAW_DIR = ROOT / "data/raw/index_pr"
MANIFEST_PATH = ROOT / "data/normalized/index_source_manifest.csv"
REPORT_PATH = ROOT / "data/normalized/index_backfill_report.json"
INDEX_COLUMNS = ix.ICOLS + ["CATEGORY"]


def weekdays(start: date, end: date):
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


def verify_pr_archive(raw: bytes, requested_date: date) -> str:
    """Require the archive's PD member filename to encode the requested date."""
    if not zipfile.is_zipfile(io.BytesIO(raw)):
        raise ValueError("NSE PR response is not a ZIP archive")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = [name for name in archive.namelist()
                   if Path(name).name.lower().startswith("pd")
                   and Path(name).suffix.lower() == ".csv"]
    if len(members) != 1:
        raise ValueError(f"Expected exactly one PD CSV member, found {members}")
    member = Path(members[0]).name
    match = re.fullmatch(r"pd(\\d{6})\\.csv", member, flags=re.IGNORECASE)
    if not match:
        raise ValueError(f"Unrecognised NSE PR member date: {member}")
    observed = date.strptime(match.group(1), "%d%m%y") if hasattr(date, "strptime") else None
    if observed is None:
        from datetime import datetime
        observed = datetime.strptime(match.group(1), "%d%m%y").date()
    if observed != requested_date:
        raise ValueError(f"Stale/mismatched PR archive: requested {requested_date}, member is {observed}")
    return members[0]


def merge_index_rows(existing: pd.DataFrame, incoming: pd.DataFrame) -> pd.DataFrame:
    """Merge idempotently; preserve existing observations and reject conflicts."""
    old = existing.copy() if existing is not None else pd.DataFrame(columns=INDEX_COLUMNS)
    new = incoming.copy() if incoming is not None else pd.DataFrame(columns=INDEX_COLUMNS)
    for frame in (old, new):
        for column in INDEX_COLUMNS:
            if column not in frame:
                frame[column] = pd.NA
        frame["DATE"] = pd.to_datetime(frame["DATE"], errors="coerce").dt.strftime("%Y-%m-%d")
        frame["INDEX"] = frame["INDEX"].astype(str).str.strip()
    combined = pd.concat([old[INDEX_COLUMNS], new[INDEX_COLUMNS]], ignore_index=True)
    if combined["DATE"].isna().any() or combined["INDEX"].eq("").any():
        raise ValueError("Index history contains an invalid DATE or INDEX")
    numeric = ["PREV_CLOSE", "OPEN", "HIGH", "LOW", "CLOSE", "HI_52_WK", "LO_52_WK"]
    for column in numeric:
        combined[column] = pd.to_numeric(combined[column], errors="coerce")
    for (day, name), group in combined.groupby(["DATE", "INDEX"], sort=False):
        if len(group[numeric].drop_duplicates()) > 1:
            raise ValueError(f"Conflicting existing/incoming index observation: {day} / {name}")
    combined = combined.drop_duplicates(["DATE", "INDEX"], keep="last")
    combined["CATEGORY"] = combined["CATEGORY"].fillna("").astype(str).str.strip()
    return combined[INDEX_COLUMNS].sort_values(["DATE", "INDEX"]).reset_index(drop=True)


def run(start: date, end: date, raw_dir: Path = RAW_DIR, index_path: Path = INDEX_PATH,
        manifest_path: Path = MANIFEST_PATH, min_sessions: int = 253):
    if end < start:
        raise ValueError("--end must be on or after --start")
    raw_dir.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update(ub.HEADERS)
    try:
        session.get("https://www.nseindia.com/", timeout=20)
    except requests.RequestException:
        pass

    existing = pd.read_csv(index_path) if index_path.exists() else pd.DataFrame(columns=INDEX_COLUMNS)
    incoming, manifest, missing = [], [], []
    for day in weekdays(start, end):
        path = raw_dir / f"PR{day:%d%m%y}.zip"
        payload = None
        if path.exists():
            payload = path.read_bytes()
        else:
            payload = ix.download_pr(day, session=session)
            if payload is None:
                missing.append({"DATE": day.isoformat(), "STATUS": "NOT_PUBLISHED_OR_UNAVAILABLE"})
                continue
            path.write_bytes(payload)
        member = verify_pr_archive(payload, day)
        digest = hashlib.sha256(payload).hexdigest()
        indices, _, _ = ix.read_pd(payload, day)
        if len(indices) < 50 or ix.BENCH not in set(indices["INDEX"]):
            raise ValueError(f"{day}: index pack incomplete ({len(indices)} rows; Nifty 500 present={ix.BENCH in set(indices['INDEX'])})")
        indices["CATEGORY"] = indices["INDEX"].map(ix.CATEGORY).fillna("NOT AVAILABLE")
        incoming.append(indices[INDEX_COLUMNS])
        manifest.append({"TRADE_DATE": day.isoformat(), "SOURCE_FILE": str(path.relative_to(ROOT)),
                         "ARCHIVE_MEMBER": member, "SOURCE_SHA256": digest,
                         "INDEX_ROWS": int(len(indices)), "STATUS": "VERIFIED"})
        print(f"Verified index pack {day.isoformat()}: {len(indices)} index rows")

    new = pd.concat(incoming, ignore_index=True) if incoming else pd.DataFrame(columns=INDEX_COLUMNS)
    merged = merge_index_rows(existing, new)
    sessions = int(merged.loc[merged["INDEX"].eq(ix.BENCH), "DATE"].nunique())
    if sessions < min_sessions:
        raise RuntimeError(f"Only {sessions} Nifty 500 sessions available; {min_sessions} required")
    index_path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(index_path, index=False)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    old_manifest = pd.read_csv(manifest_path) if manifest_path.exists() else pd.DataFrame()
    all_manifest = pd.concat([old_manifest, pd.DataFrame(manifest)], ignore_index=True)
    if not all_manifest.empty:
        all_manifest = all_manifest.drop_duplicates(["TRADE_DATE"], keep="last").sort_values("TRADE_DATE")
    all_manifest.to_csv(manifest_path, index=False)
    report = {"start_date": start.isoformat(), "end_date": end.isoformat(),
              "nifty500_sessions": sessions, "index_rows": int(len(merged)),
              "new_verified_sessions": int(len(manifest)), "missing_weekdays": missing,
              "source_manifest": str(manifest_path.relative_to(ROOT)),
              "status": "VERIFIED" if sessions >= min_sessions else "INSUFFICIENT HISTORY"}
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
    parser.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--index", type=Path, default=INDEX_PATH)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--min-sessions", type=int, default=253)
    args = parser.parse_args()
    run(args.start, args.end, args.raw_dir, args.index, args.manifest, args.min_sessions)


if __name__ == "__main__":
    main()
