#!/usr/bin/env python3
"""Backfill NSE equity bhav copies and index PR packs over a date range.

Example:
  python scripts/backfill_history.py --start 2026-11-01 --end 2026-12-04

Weekends and NSE non-trading days with no published archive are recorded as
skipped. Dates are merged idempotently into the existing master datasets.
"""
import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import update_bhav as ub
import index_daily as ix
import sector_rotation as sr
import stock_indicators as si


def dates_between(start: date, end: date):
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", required=True, help="Start date YYYY-MM-DD")
    parser.add_argument("--end", required=True, help="End date YYYY-MM-DD")
    args = parser.parse_args()
    start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    if end < start:
        parser.error("--end must be on or after --start")

    log = []
    latest_bhav = None
    captured = 0
    # Reuse one NSE session for the full date range. Creating a fresh session
    # and warming cookies twice for every historical day needlessly slows a
    # 200-session backfill and increases the chance of rate limiting.
    session = requests.Session()
    session.headers.update(ub.HEADERS)
    try:
        session.get("https://www.nseindia.com", timeout=20)
    except Exception:
        pass
    for day in dates_between(start, end):
        day_text = day.isoformat()
        print(f"\n=== Historical session candidate: {day_text} ===")
        try:
            bhav_raw = ub.download(day, session=session)
            if bhav_raw is None:
                print(f"SKIP {day_text}: no equity bhav copy (holiday or archive unavailable)")
                log.append((day_text, "SKIPPED", "equity bhav copy unavailable"))
                continue
            bhav = ub.parse(bhav_raw)
            errors = ub.validate(bhav, day)
            if errors:
                message = "; ".join(errors)
                # NSE's legacy fallback occasionally serves the previous
                # session's file for the requested date. Do not mislabel it;
                # record the mismatch and continue with the next session.
                if any("file date" in error.lower() for error in errors):
                    print(f"SKIP {day_text}: NSE returned a stale/mismatched archive: {message}")
                    log.append((day_text, "SKIPPED", message))
                    continue
                raise ValueError("Equity validation failed: " + message)

            pr_raw = ix.download_pr(day, session=session)
            if pr_raw is None:
                print(f"SKIP {day_text}: index PR archive unavailable")
                log.append((day_text, "SKIPPED", "index PR archive unavailable"))
                continue
            idx, stocks, excluded = ix.read_pd(pr_raw, day)
            if len(idx) < 50 or ix.BENCH not in set(idx["INDEX"]):
                raise ValueError(f"Index validation failed: {len(idx)} selected rows; benchmark present={ix.BENCH in set(idx['INDEX'])}")

            ub.RAW.mkdir(parents=True, exist_ok=True)
            bhav_ext = "zip" if bhav_raw[:2] == b"PK" else "csv"
            (ub.RAW / f"nse_cm_{day:%Y%m%d}.{bhav_ext}").write_bytes(bhav_raw)
            (ub.RAW / f"PR{day:%d%m%y}.zip").write_bytes(pr_raw)
            ub.update_master(bhav)
            ix.update_index_master(idx)
            latest_bhav = bhav
            captured += 1
            log.append((day_text, "CAPTURED", f"equity_rows={len(bhav)}; index_rows={len(idx)}"))
        except Exception as exc:
            print(f"ERROR {day_text}: {exc}")
            log.append((day_text, "ERROR", str(exc)))
            raise

    if captured == 0:
        raise RuntimeError("No historical sessions were captured; no calculations were run.")

    # Refresh the equity workbook once, using the latest successfully captured day.
    ub.export_sheets(latest_bhav)

    # Refresh the index analysis workbook for the latest date in the combined master.
    index_master = pd.read_csv(ix.INDEX_MASTER)
    latest_index_date = sorted(index_master["DATE"].astype(str).unique())[-1]
    latest_day = date.fromisoformat(latest_index_date)
    latest_pr_path = ub.RAW / f"PR{latest_day:%d%m%y}.zip"
    if latest_pr_path.exists():
        _, latest_stocks, latest_excluded = ix.read_pd(latest_pr_path.read_bytes(), latest_day)
        full_index = pd.read_csv(ix.INDEX_MASTER)
        with pd.ExcelWriter(ix.ANALYSIS, engine="openpyxl") as writer:
            ix.index_strength(full_index, latest_index_date).to_excel(writer, sheet_name="Index_Strength", index=False)
            ix.breadth(latest_stocks, latest_index_date).to_excel(writer, sheet_name="Market_Breadth", index=False)
            ix.status(full_index).to_excel(writer, sheet_name="Data_Status", index=False)
            latest_excluded.to_excel(writer, sheet_name="Excluded_Indices", index=False)
        print(f"Refreshed {ix.ANALYSIS.name} for {latest_index_date}")

    log_path = ub.DATA / "historical_backfill_log.csv"
    pd.DataFrame(log, columns=["DATE", "STATUS", "DETAIL"]).to_csv(log_path, index=False)
    print(f"\nBackfill complete: {captured} sessions captured from {start} to {end}.")
    print(f"Backfill log: {log_path}")
    master = sr.load_master()
    rotation = sr.calculate_rotation(master)
    regime = sr.market_regime(rotation)
    status = sr.data_status(master, rotation)
    sr.CSV_OUT.parent.mkdir(parents=True, exist_ok=True)
    rotation.to_csv(sr.CSV_OUT, index=False)
    with pd.ExcelWriter(sr.XLSX_OUT, engine="openpyxl") as writer:
        rotation.to_excel(writer, sheet_name="All_Indices", index=False)
        rotation[rotation["CATEGORY"] == "Sector"].to_excel(writer, sheet_name="Sector_Rotation", index=False)
        rotation[rotation["CATEGORY"] == "Thematic"].to_excel(writer, sheet_name="Thematic_Rotation", index=False)
        rotation[rotation["CATEGORY"].isin(["Broad", "Market-cap"])].to_excel(writer, sheet_name="Market_Context", index=False)
        regime.to_excel(writer, sheet_name="Market_Regime", index=False)
        status.to_excel(writer, sheet_name="Data_Status", index=False)
    print(f"Latest date: {rotation['AS_OF_DATE'].iloc[0]}")
    print(f"Selected index rows: {len(rotation)}")
    print(f"Rotation CSV: {sr.CSV_OUT}")
    print(f"Rotation workbook: {sr.XLSX_OUT}")
    stock_indicators = si.calculate(si.load_prices())
    si.OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    stock_indicators.to_csv(si.OUTPUT, index=False)
    print(f"Stock indicator rows: {len(stock_indicators)}")
    print(f"Stock indicators CSV: {si.OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
