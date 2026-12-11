#!/usr/bin/env python3
"""Download official NSE and BSE daily EOD reports and build the shared Parquet store.

Only public exchange bhavcopy URLs are used. Missing dates are recorded, not
filled. Raw files are retained locally with their original bytes and hashes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

THREAD_LOCAL = threading.local()

ROOT = Path(__file__).resolve().parents[1]
HOLIDAY_FILE = ROOT / "data" / "reference" / "exchange_holidays.csv"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.normalize_eod import combine_frames
from scripts.normalize_nse_eod import normalize_frame

NSE_URLS = (
    "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{ymd}_F_0000.csv.zip",
    "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{dmy}.csv",
    "https://archives.nseindia.com/content/historical/EQUITIES/{year}/{month}/cm{legacy}bhav.csv.zip",
)
BSE_URL = "https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{ymd}_F_0000.CSV"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Origin": "https://www.nseindia.com",
    "Referer": "https://www.nseindia.com/",
}


def weekdays(start: date, end: date):
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


def worker_session(exchange: str) -> requests.Session:
    key = exchange.lower()
    if hasattr(THREAD_LOCAL, key):
        return getattr(THREAD_LOCAL, key)
    session = requests.Session()
    retry = Retry(total=3, connect=3, read=3, backoff_factor=0.4,
                  status_forcelist=[403, 429, 500, 502, 503, 504],
                  allowed_methods=frozenset(["GET"]))
    adapter = HTTPAdapter(max_retries=retry, pool_connections=4, pool_maxsize=4)
    session.mount("https://", adapter)
    referer = "https://www.nseindia.com/" if exchange == "NSE" else "https://www.bseindia.com/"
    session.headers.update({**HEADERS, "Referer": referer,
                            "Cache-Control": "no-cache", "Pragma": "no-cache"})
    try:
        session.get(referer, timeout=15)
    except requests.RequestException:
        pass
    setattr(THREAD_LOCAL, key, session)
    return session


def fetch(session: requests.Session, urls: tuple[str, ...], label: str) -> bytes | None:
    for url in urls:
        try:
            response = session.get(url, timeout=(10, 30))
            if response.status_code == 404:
                continue
            response.raise_for_status()
            payload = response.content
            if payload and not payload.lstrip().startswith(b"<!DOCTYPE html") and not payload.lstrip().startswith(b"<html"):
                return payload
        except requests.RequestException as exc:
            print(f"{label} fetch warning: {exc}")
    return None


def load_holidays(path: Path, start: date, end: date):
    if not path.exists():
        raise FileNotFoundError(f"Official exchange holiday calendar is missing: {path}")
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    required = {"EXCHANGE", "SESSION_DATE", "SESSION_STATUS", "SOURCE", "VERIFICATION_STATUS"}
    if required - set(frame.columns):
        raise ValueError(f"Holiday calendar missing columns: {sorted(required - set(frame.columns))}")
    frame["EXCHANGE"] = frame["EXCHANGE"].str.upper().str.strip()
    frame["SESSION_STATUS"] = frame["SESSION_STATUS"].str.upper().str.strip()
    frame["VERIFICATION_STATUS"] = frame["VERIFICATION_STATUS"].str.upper().str.strip()
    frame["SESSION_DATE"] = pd.to_datetime(frame["SESSION_DATE"], errors="coerce").dt.date
    frame = frame[(frame["SESSION_DATE"] >= start) & (frame["SESSION_DATE"] <= end)]
    if frame["SESSION_DATE"].isna().any() or not frame["EXCHANGE"].isin(["NSE", "BSE"]).all():
        raise ValueError("Invalid exchange/date in official holiday calendar")
    if not frame["SESSION_STATUS"].isin(["HOLIDAY", "SPECIAL_OPEN"]).all():
        raise ValueError("Holiday calendar SESSION_STATUS must be HOLIDAY or SPECIAL_OPEN")
    if not frame["VERIFICATION_STATUS"].eq("VERIFIED").all() or frame["SOURCE"].str.strip().eq("").any():
        raise ValueError("Holiday calendar rows must have verified sources")
    if frame.duplicated(["EXCHANGE", "SESSION_DATE"], keep=False).any():
        raise ValueError("Duplicate exchange/date in official holiday calendar")
    lookup = {(r.EXCHANGE, r.SESSION_DATE): r for r in frame.itertuples(index=False)}
    return frame, lookup


def save_raw(root: Path, exchange: str, day: date, payload: bytes) -> Path:
    folder = root / exchange
    folder.mkdir(parents=True, exist_ok=True)
    suffix = ".zip" if payload[:2] == b"PK" else ".csv"
    path = folder / f"{exchange.lower()}_cm_{day:%Y%m%d}{suffix}"
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() != hashlib.sha256(payload).hexdigest():
        raise RuntimeError(f"Refusing to overwrite different raw source bytes: {path}")
    if not path.exists():
        path.write_bytes(payload)
    return path


def load_raw(path: Path, exchange: str):
    from scripts.normalize_nse_eod import read_source
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    raw, member = read_source(path)
    normalized = normalize_frame(raw, member, digest, exchange=exchange)
    return normalized, {
        "exchange": exchange, "trade_date_file": path.stem[-8:],
        "source_file": str(path), "archive_member": member,
        "sha256": digest, "rows": int(len(raw)),
        "valid_rows": int(normalized["validation_status"].eq("VALID").sum()),
        "review_rows": int(normalized["validation_status"].eq("REVIEW").sum()),
    }


def run(start: date, end: date, raw_dir: Path, output: Path, max_sessions: int = 400,
        holiday_path: Path = HOLIDAY_FILE):
    if end < start:
        raise ValueError("end date must be on or after start date")
    if (end - start).days > max_sessions:
        raise ValueError(f"Requested range exceeds {max_sessions} calendar days")
    official_calendar, holiday_lookup = load_holidays(holiday_path, start, end)
    special_dates = {d for (exchange, d), row in holiday_lookup.items()
                     if row.SESSION_STATUS == "SPECIAL_OPEN"}
    requested_days = sorted(set(weekdays(start, end)) | special_dates)
    captured, missing = [], []

    def fetch_one(exchange, day):
        holiday = holiday_lookup.get((exchange, day))
        if holiday is not None and holiday.SESSION_STATUS == "HOLIDAY":
            return None, {"exchange": exchange, "date": day.isoformat(),
                          "status": "OFFICIAL_HOLIDAY", "source": holiday.SOURCE,
                          "description": getattr(holiday, "DESCRIPTION", "")}
        if exchange == "NSE":
            urls = tuple(url.format(
                ymd=day.strftime("%Y%m%d"), dmy=day.strftime("%d%m%Y"),
                year=day.strftime("%Y"), month=day.strftime("%b").upper(),
                legacy=day.strftime("%d%b%Y").upper(),
            ) for url in NSE_URLS)
        else:
            urls = (BSE_URL.format(ymd=day.strftime("%Y%m%d")),)
        payload = fetch(worker_session(exchange), urls, f"{exchange} {day}")
        if exchange == "NSE":
            time.sleep(0.35)
        if payload is None:
            return None, {"exchange": exchange, "date": day.isoformat(),
                          "status": "NOT_PUBLISHED_OR_UNAVAILABLE"}
        return save_raw(raw_dir, exchange, day, payload), None

    print(f"Downloading {len(requested_days)} NSE and {len(requested_days)} BSE exchange/date source files")
    # NSE archives apply stricter rate limits; use one warmed session at a time.
    # BSE downloads remain parallel because the BSE endpoint has separate limits.
    with ThreadPoolExecutor(max_workers=1) as nse_pool, ThreadPoolExecutor(max_workers=4) as bse_pool:
        futures = {}
        for day in requested_days:
            futures[nse_pool.submit(fetch_one, "NSE", day)] = ("NSE", day)
            futures[bse_pool.submit(fetch_one, "BSE", day)] = ("BSE", day)
        for future in as_completed(futures):
            path, issue = future.result()
            if path is not None:
                captured.append(path)
                print(f"Downloaded {futures[future][0]} {futures[future][1].isoformat()}")
            if issue is not None:
                missing.append(issue)
                print(f"Recorded {issue['status']}: {issue['exchange']} {issue['date']}")
    if not captured:
        raise RuntimeError("No official EOD files were downloaded; Parquet was not changed")

    frames, sources = [], []
    seen_actual_dates = set()
    for path in sorted(captured):
        exchange = "NSE" if path.parent.name.upper() == "NSE" else "BSE"
        frame, source = load_raw(path, exchange)
        requested_day = pd.to_datetime(path.stem[-8:], format="%Y%m%d", errors="raise").date()
        observed_days = set(pd.to_datetime(frame["trade_date"], errors="coerce").dropna().dt.date.tolist())
        if len(observed_days) != 1:
            raise ValueError(f"{exchange} source has no single embedded trade date: {path.name}: {sorted(observed_days)}")
        observed_day = next(iter(observed_days))
        source["requested_date"] = requested_day.isoformat()
        source["trade_date_file"] = observed_day.strftime("%Y%m%d")
        if observed_day != requested_day:
            if (exchange, observed_day) in seen_actual_dates:
                # Some archive endpoints return the previous file when the
                # requested date has no report. Keep the bytes and record the
                # gap; never relabel the previous session as the requested day.
                source["valid_rows"] = 0
                source["rows_in_scope"] = 0
                source["source_status"] = "DUPLICATE_ARCHIVE_POINTER"
                sources.append(source)
                missing.append({"exchange": exchange, "date": requested_day.isoformat(),
                                "status": "DUPLICATE_ARCHIVE_POINTER",
                                "observed_date": observed_day.isoformat(),
                                "source_file": str(path)})
                continue
            raise ValueError(f"{exchange} unexpected source date for {path.name}: requested {requested_day}, observed {observed_day}")
        seen_actual_dates.add((exchange, observed_day))
        # Retain exchange-specific primary Main Board series in the working
        # stock-price universe. No symbol-based identity matching is applied.
        series = frame["series"].astype("string").str.upper()
        if exchange == "NSE":
            frame = frame[series.isin({"EQ", "BE", "BZ"})].copy()
        else:
            frame = frame[~series.isin({"M", "MT", "MS", "TS"})].copy()
        frames.append(frame)
        source["rows_in_scope"] = int(len(frame))
        source["source_status"] = "VALID_SOURCE_DATE"
        sources.append(source)

    existing = pd.read_parquet(output) if output.exists() else None
    combined = combine_frames(frames, existing=existing)
    output.parent.mkdir(parents=True, exist_ok=True)
    combined.to_parquet(output, index=False)
    manifest = {
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "downloaded_files": len(sources), "nse_files": sum(x["exchange"] == "NSE" for x in sources),
        "bse_files": sum(x["exchange"] == "BSE" for x in sources),
        "missing_exchange_dates": missing, "sources": sources,
        "official_calendar": official_calendar.to_dict(orient="records"),
        "holiday_calendar_source": str(holiday_path),
        "holiday_calendar_sha256": hashlib.sha256(holiday_path.read_bytes()).hexdigest(),
        "total_parquet_rows": int(len(combined)),
        "valid_rows": int(combined["validation_status"].eq("VALID").sum()),
        "review_rows": int(combined["validation_status"].eq("REVIEW").sum()),
        "price_adjustment_status": "UNADJUSTED",
        "identity_status": "EXCHANGE IDENTIFIERS PRESERVED; NO UNVERIFIED SECURITY IDS ASSIGNED",
        "note": "Public EOD files are retained as raw inputs. Missing sessions are not filled. NSE/BSE exchange calendars can differ.",
    }
    output.with_suffix(".manifest.json").write_text(
        json.dumps(manifest, indent=2, default=str), encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in manifest.items() if k != "sources"}, indent=2, default=str))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True, type=date.fromisoformat)
    parser.add_argument("--end", required=True, type=date.fromisoformat)
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw/eod"))
    parser.add_argument("--out", type=Path, default=Path("data/processed/eod_prices.parquet"))
    parser.add_argument("--max-calendar-days", type=int, default=400)
    parser.add_argument("--holidays", type=Path, default=HOLIDAY_FILE)
    args = parser.parse_args()
    run(args.start, args.end, args.raw_dir, args.out, args.max_calendar_days, args.holidays)


if __name__ == "__main__":
    main()
