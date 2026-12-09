#!/usr/bin/env python3
"""Isolated NSE historical price backfill for Phase 1 stock discovery.

This script deliberately does not call production master writers, sector
rotation, stock indicators, Excel export, or Google Sheets sync.
All downloads and outputs stay below data/phase1_history/.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import update_bhav as ub
from scripts import index_daily as ix

DEFAULT_OUT = ROOT / "data" / "phase1_history"
KEEP_SERIES = {"EQ", "BE", "BZ", "SM", "ST", "SZ"}
PRICE_COLUMNS = ["DATE", "SYMBOL", "SERIES", "CLOSE"]
INDEX_COLUMNS = ["DATE", "INDEX", "CLOSE"]


def weekdays(start: date, end: date):
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


def read_cached_or_download(path: Path, downloader, day: date) -> bytes | None:
    if path.exists():
        return path.read_bytes()
    raw = downloader(day)
    if raw is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    return raw


def parse_bhav(raw: bytes, expected_day: date) -> pd.DataFrame:
    frame = ub.parse(raw)
    dates = set(frame["DATE"].astype(str))
    if dates != {expected_day.isoformat()}:
        raise ValueError(f"Bhavcopy date mismatch: expected {expected_day}, received {sorted(dates)}")
    frame["SERIES"] = frame["SERIES"].astype(str).str.strip().str.upper()
    frame = frame[frame["SERIES"].isin(KEEP_SERIES)].copy()
    if not frame["SERIES"].eq("EQ").any():
        raise ValueError("Bhavcopy has no EQ rows; archive may be incomplete or wrong")
    if frame.duplicated(["DATE", "SYMBOL", "SERIES"]).any():
        raise ValueError("Duplicate DATE/SYMBOL/SERIES rows in bhavcopy")
    frame["CLOSE"] = pd.to_numeric(frame["CLOSE"], errors="coerce")
    frame = frame[frame["CLOSE"].gt(0)]
    return frame[PRICE_COLUMNS].sort_values(["SYMBOL", "SERIES"]).reset_index(drop=True)


def parse_indices(raw: bytes, expected_day: date) -> pd.DataFrame:
    frame, _, _ = ix.read_pd(raw, expected_day)
    frame = frame[INDEX_COLUMNS].copy()
    frame["CLOSE"] = pd.to_numeric(frame["CLOSE"], errors="coerce")
    frame = frame[frame["CLOSE"].gt(0)]
    if not frame["DATE"].astype(str).eq(expected_day.isoformat()).all():
        raise ValueError("Index PR archive date mismatch")
    if ix.BENCH not in set(frame["INDEX"]):
        raise ValueError(f"Required benchmark {ix.BENCH!r} missing from index PR archive")
    if frame.duplicated(["DATE", "INDEX"]).any():
        raise ValueError("Duplicate DATE/INDEX rows in index PR archive")
    return frame.sort_values("INDEX").reset_index(drop=True)


def run_backfill(start: date, end: date, output_dir: Path,
                 bhav_downloader=None, index_downloader=None) -> dict:
    if end < start:
        raise ValueError("--end must be on or after --start")
    bhav_downloader = bhav_downloader or ub.download
    index_downloader = index_downloader or ix.download_pr

    raw_dir = output_dir / "raw"
    daily_bhav = output_dir / "daily" / "bhav"
    daily_index = output_dir / "daily" / "indices"
    for folder in (raw_dir, daily_bhav, daily_index):
        folder.mkdir(parents=True, exist_ok=True)

    log_rows = []
    captured = 0
    for day in weekdays(start, end):
        bhav_raw_path = raw_dir / f"bhav_{day:%Y%m%d}.bin"
        index_raw_path = raw_dir / f"PR{day:%d%m%y}.zip"
        try:
            bhav_raw = read_cached_or_download(bhav_raw_path, bhav_downloader, day)
            if bhav_raw is None:
                log_rows.append((day.isoformat(), "SKIPPED", "NSE equity bhavcopy unavailable"))
                continue
            index_raw = read_cached_or_download(index_raw_path, index_downloader, day)
            if index_raw is None:
                log_rows.append((day.isoformat(), "SKIPPED", "NSE index PR archive unavailable"))
                continue

            prices = parse_bhav(bhav_raw, day)
            indices = parse_indices(index_raw, day)
            prices.to_csv(daily_bhav / f"{day.isoformat()}.csv", index=False)
            indices.to_csv(daily_index / f"{day.isoformat()}.csv", index=False)
            series_counts = prices["SERIES"].value_counts().to_dict()
            detail = ";".join(f"{key}={value}" for key, value in sorted(series_counts.items()))
            log_rows.append((day.isoformat(), "CAPTURED",
                             f"price_rows={len(prices)}; index_rows={len(indices)}; series={detail}"))
            captured += 1
            print(f"CAPTURED {day}: {len(prices)} equity rows; series {detail}")
        except Exception as exc:
            log_rows.append((day.isoformat(), "ERROR", str(exc)))
            raise

    bhav_parts = [pd.read_csv(p) for p in sorted(daily_bhav.glob("*.csv"))]
    index_parts = [pd.read_csv(p) for p in sorted(daily_index.glob("*.csv"))]
    if not bhav_parts or not index_parts:
        raise RuntimeError("No complete historical sessions available; output not generated")

    bhav_all = pd.concat(bhav_parts, ignore_index=True).drop_duplicates(
        ["DATE", "SYMBOL", "SERIES"], keep="last"
    ).sort_values(["DATE", "SYMBOL", "SERIES"])
    index_all = pd.concat(index_parts, ignore_index=True).drop_duplicates(
        ["DATE", "INDEX"], keep="last"
    ).sort_values(["DATE", "INDEX"])
    bhav_all.to_csv(output_dir / "bhav_history.csv", index=False)
    index_all.to_csv(output_dir / "index_history.csv", index=False)
    pd.DataFrame(log_rows, columns=["DATE", "STATUS", "DETAIL"]).to_csv(
        output_dir / "backfill_log.csv", index=False
    )

    benchmark = index_all[index_all["INDEX"].eq(ix.BENCH)]
    dates = sorted(benchmark["DATE"].astype(str).unique())
    series_summary = bhav_all.groupby("SERIES").agg(
        rows=("CLOSE", "size"), symbols=("SYMBOL", "nunique"),
        first_date=("DATE", "min"), last_date=("DATE", "max")
    ).reset_index()
    series_summary.to_csv(output_dir / "series_coverage.csv", index=False)

    # Coverage for every index in the official daily PR archives. This is
    # diagnostic only: it does not imply that an index is a valid benchmark
    # for any particular stock.
    total_sessions = int(index_all["DATE"].nunique())
    index_coverage = index_all.groupby("INDEX").agg(
        rows=("CLOSE", "size"),
        sessions=("DATE", "nunique"),
        first_date=("DATE", "min"),
        last_date=("DATE", "max"),
    ).reset_index()
    index_coverage["coverage_pct"] = (
        index_coverage["sessions"] / total_sessions * 100
    ).round(2) if total_sessions else 0.0
    index_coverage = index_coverage.sort_values(
        ["sessions", "INDEX"], ascending=[False, True]
    )
    index_coverage.to_csv(output_dir / "index_coverage.csv", index=False)

    summary = {
        "requested_start": start.isoformat(),
        "requested_end": end.isoformat(),
        "captured_sessions_this_run": captured,
        "total_bhav_sessions": int(bhav_all["DATE"].nunique()),
        "total_index_sessions": total_sessions,
        "total_distinct_indices": int(index_all["INDEX"].nunique()),
        "nifty500_sessions": len(dates),
        "nifty500_first_date": dates[0] if dates else "",
        "nifty500_last_date": dates[-1] if dates else "",
        "bhav_rows": len(bhav_all),
        "series": {str(k): int(v) for k, v in bhav_all["SERIES"].value_counts().items()},
        "index_coverage_file": str(output_dir / "index_coverage.csv"),
        "output_dir": str(output_dir),
    }
    pd.DataFrame([summary]).to_json(output_dir / "summary.json", orient="records", indent=2)
    print("Backfill summary:")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    print(f"  series_coverage: {output_dir / 'series_coverage.csv'}")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2026-05-01", help="Start date YYYY-MM-DD")
    parser.add_argument("--end", help="End date YYYY-MM-DD; defaults to latest completed NSE session candidate")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end) if args.end else ub.default_date()
    run_backfill(start, end, Path(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
