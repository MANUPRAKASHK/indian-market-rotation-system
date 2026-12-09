#!/usr/bin/env python3
"""Phase 2 NSE OHLCV history expansion and weekly aggregation.

Uses only NSE public bhavcopy and daily index PR archives. Raw source files,
normalized daily OHLCV, and weekly OHLCV are isolated under data/phase2_history.
No production writers, Google Sheets, or Phase 1 outputs are modified.
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import update_bhav as ub
from scripts import index_daily as ix

SERIES = {"EQ", "BE", "BZ", "SM", "ST", "SZ"}
OHLCV = ["DATE", "SYMBOL", "SERIES", "PREV_CLOSE", "OPEN", "HIGH", "LOW",
         "CLOSE", "VOLUME", "TURNOVER_LACS", "TRADES", "DELIV_QTY", "DELIV_PCT"]
INDEX_OHLC = ["DATE", "INDEX", "PREV_CLOSE", "OPEN", "HIGH", "LOW",
              "CLOSE", "HI_52_WK", "LO_52_WK"]


def weekdays(start: date, end: date):
    d = start
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def parse_bhav_ohlcv(raw: bytes, expected: date) -> pd.DataFrame:
    frame = ub.parse(raw)
    frame["SERIES"] = frame["SERIES"].astype(str).str.strip().str.upper()
    frame = frame[frame["SERIES"].isin(SERIES)].copy()
    frame = frame[OHLCV].copy()
    if set(frame["DATE"].astype(str)) != {expected.isoformat()}:
        raise ValueError(f"Bhavcopy date mismatch for {expected}")
    numeric = OHLCV[3:]
    for col in numeric:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    if frame.duplicated(["DATE", "SYMBOL", "SERIES"]).any():
        raise ValueError(f"Duplicate symbol/series rows on {expected}")
    eq = frame[frame["SERIES"].eq("EQ")]
    if eq.empty:
        raise ValueError(f"No EQ rows for {expected}")
    if eq[["OPEN", "HIGH", "LOW", "CLOSE"]].isna().any().any():
        raise ValueError(f"Missing EQ OHLC values for {expected}")
    if (eq["CLOSE"] <= 0).any() or (eq["HIGH"] < eq["LOW"]).any():
        raise ValueError(f"Invalid EQ prices for {expected}")
    if (eq["VOLUME"].dropna() < 0).any():
        raise ValueError(f"Negative EQ volume for {expected}")
    return frame.sort_values(["SYMBOL", "SERIES"]).reset_index(drop=True)


def parse_index_ohlc(raw: bytes, expected: date) -> pd.DataFrame:
    idx, _, _ = ix.read_pd(raw, expected)
    out = idx[INDEX_OHLC].copy()
    if out.empty or "Nifty 500" not in set(out["INDEX"]):
        raise ValueError(f"Index archive missing Nifty 500 on {expected}")
    if out.duplicated(["DATE", "INDEX"]).any():
        raise ValueError(f"Duplicate index rows on {expected}")
    return out.sort_values("INDEX").reset_index(drop=True)


def aggregate_weekly(daily: pd.DataFrame) -> pd.DataFrame:
    """Aggregate completed Monday-Friday trading weeks; no partial latest week."""
    required = set(OHLCV)
    if not required.issubset(daily.columns):
        raise ValueError(f"Daily history missing columns: {sorted(required-set(daily.columns))}")
    d = daily.copy()
    d["DATE"] = pd.to_datetime(d["DATE"], errors="raise")
    d = d.sort_values(["SYMBOL", "SERIES", "DATE"])
    d["WEEK_END"] = d["DATE"].dt.to_period("W-FRI").dt.end_time.dt.normalize()
    latest_week = d["WEEK_END"].max()
    # A week is complete only when data reaches its Friday or a known NSE
    # trading session on Friday. We conservatively exclude the latest bucket
    # unless its last observed date is Friday.
    last_observed = d["DATE"].max()
    if last_observed.weekday() != 4:
        d = d[d["WEEK_END"] < latest_week]
    rows = []
    for (symbol, series, week), g in d.groupby(["SYMBOL", "SERIES", "WEEK_END"], sort=True):
        g = g.sort_values("DATE")
        rows.append({
            "WEEK_END": week.date().isoformat(), "SYMBOL": symbol, "SERIES": series,
            "OPEN": g.iloc[0]["OPEN"], "HIGH": g["HIGH"].max(), "LOW": g["LOW"].min(),
            "CLOSE": g.iloc[-1]["CLOSE"], "VOLUME": g["VOLUME"].sum(min_count=1),
            "TURNOVER_LACS": g["TURNOVER_LACS"].sum(min_count=1),
            "TRADES": g["TRADES"].sum(min_count=1),
            "DELIV_QTY": g["DELIV_QTY"].sum(min_count=1),
            "SESSION_COUNT": int(g["DATE"].nunique()),
            "FIRST_SESSION": g["DATE"].min().date().isoformat(),
            "LAST_SESSION": g["DATE"].max().date().isoformat(),
        })
    return pd.DataFrame(rows)


def run(start: date, end: date, out: Path, bhav_downloader=None, index_downloader=None):
    if end < start:
        raise ValueError("--end must not precede --start")
    bhav_downloader = bhav_downloader or ub.download
    index_downloader = index_downloader or ix.download_pr
    raw_dir = out / "raw"
    daily_dir = out / "daily"
    raw_dir.mkdir(parents=True, exist_ok=True)
    daily_dir.mkdir(parents=True, exist_ok=True)
    log = []
    for day in weekdays(start, end):
        bhav_file = raw_dir / f"bhav_{day:%Y%m%d}.bin"
        index_file = raw_dir / f"PR{day:%d%m%y}.zip"
        try:
            braw = bhav_file.read_bytes() if bhav_file.exists() else bhav_downloader(day)
            iraw = index_file.read_bytes() if index_file.exists() else index_downloader(day)
            if braw is None or iraw is None:
                log.append((day.isoformat(), "UNAVAILABLE", "Bhavcopy or index PR archive unavailable"))
                continue
            if not bhav_file.exists(): bhav_file.write_bytes(braw)
            if not index_file.exists(): index_file.write_bytes(iraw)
            eq = parse_bhav_ohlcv(braw, day)
            indices = parse_index_ohlc(iraw, day)
            eq.to_csv(daily_dir / f"equity_{day.isoformat()}.csv.gz", index=False, compression="gzip")
            indices.to_csv(daily_dir / f"indices_{day.isoformat()}.csv.gz", index=False, compression="gzip")
            log.append((day.isoformat(), "CAPTURED", f"equity_rows={len(eq)}; index_rows={len(indices)}"))
            print(f"CAPTURED {day}: equity={len(eq)} indices={len(indices)}")
        except Exception as exc:
            log.append((day.isoformat(), "ERROR", str(exc)))
            raise
    equity_files = sorted(daily_dir.glob("equity_*.csv.gz"))
    index_files = sorted(daily_dir.glob("indices_*.csv.gz"))
    if not equity_files or not index_files:
        raise RuntimeError("No complete daily equity/index sessions captured")
    equity = pd.concat([pd.read_csv(p) for p in equity_files], ignore_index=True)
    equity = equity.drop_duplicates(["DATE", "SYMBOL", "SERIES"], keep="last")
    equity = equity.sort_values(["DATE", "SYMBOL", "SERIES"])
    indices = pd.concat([pd.read_csv(p) for p in index_files], ignore_index=True)
    indices = indices.drop_duplicates(["DATE", "INDEX"], keep="last").sort_values(["DATE", "INDEX"])
    weekly = aggregate_weekly(equity)
    out.mkdir(parents=True, exist_ok=True)
    equity.to_csv(out / "daily_ohlcv.csv.gz", index=False, compression="gzip")
    indices.to_csv(out / "index_daily_ohlc.csv.gz", index=False, compression="gzip")
    weekly.to_csv(out / "weekly_ohlcv.csv.gz", index=False, compression="gzip")
    pd.DataFrame(log, columns=["DATE", "STATUS", "DETAIL"]).to_csv(out / "download_log.csv", index=False)
    coverage = equity.groupby(["SYMBOL", "SERIES"]).agg(
        sessions=("DATE", "nunique"), first_date=("DATE", "min"), last_date=("DATE", "max")
    ).reset_index()
    coverage.to_csv(out / "security_history_coverage.csv", index=False)
    summary = {
        "requested_start": start.isoformat(), "requested_end": end.isoformat(),
        "daily_sessions": int(equity["DATE"].nunique()),
        "equity_rows": int(len(equity)), "symbols": int(equity["SYMBOL"].nunique()),
        "index_sessions": int(indices["DATE"].nunique()),
        "index_series": int(indices["INDEX"].nunique()),
        "weekly_rows": int(len(weekly)),
        "first_available_date": str(equity["DATE"].min()),
        "last_available_date": str(equity["DATE"].max()),
        "unavailable_dates": int(sum(x[1] == "UNAVAILABLE" for x in log)),
    }
    pd.Series(summary).to_json(out / "summary.json", indent=2)
    print(summary)
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", default="2024-01-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--out", default=str(ROOT / "data/phase2_history"))
    args = ap.parse_args()
    run(date.fromisoformat(args.start), date.fromisoformat(args.end) if args.end else ub.default_date(), Path(args.out))


if __name__ == "__main__":
    main()
