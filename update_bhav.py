#!/usr/bin/env python3
"""Fetch NSE equity bhav copy and update the master dataset.

Usage:
  python scripts/update_bhav.py                  # latest trading day (IST)
  python scripts/update_bhav.py --date 2026-12-03
  python scripts/update_bhav.py --file path/to/sec_bhavdata_full_03122026.csv

Exit codes: 0 = updated / weekend skip, 1 = fetch or validation error.
A missing file on a weekday (holiday, not yet published, NSE blocking) exits 1
so the GitHub Action turns red instead of silently skipping.
"""
import argparse
import io
import sys
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
MASTER = DATA / "bhav_master.csv"
DAILY = DATA / "daily"
RAW = DATA / "raw"
XLSX = DATA / "bhav_sheet.xlsx"
# Series kept in the master file (the full day file is always saved in data/daily).
MASTER_SERIES = {"EQ", "BE", "BZ", "SM", "ST"}

URLS = [  # UDiFF first (repo's format), sec_bhavdata_full fallback
    "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{ymd}_F_0000.csv.zip",
    "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{dmy}.csv",
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/all-reports",
}
COLS = ["DATE", "SYMBOL", "SERIES", "PREV_CLOSE", "OPEN", "HIGH", "LOW", "LAST",
        "CLOSE", "AVG_PRICE", "VOLUME", "TURNOVER_LACS", "TRADES", "DELIV_QTY", "DELIV_PCT"]
UDIFF_MAP = {"TradDt": "DATE", "TckrSymb": "SYMBOL", "SctySrs": "SERIES",
             "PrvsClsgPric": "PREV_CLOSE", "OpnPric": "OPEN", "HghPric": "HIGH",
             "LwPric": "LOW", "LastPric": "LAST", "ClsPric": "CLOSE",
             "TtlTradgVol": "VOLUME", "TtlNbOfTxsExctd": "TRADES"}
FULL_MAP = {"DATE1": "DATE", "OPEN_PRICE": "OPEN", "HIGH_PRICE": "HIGH",
            "LOW_PRICE": "LOW", "LAST_PRICE": "LAST", "CLOSE_PRICE": "CLOSE",
            "TTL_TRD_QNTY": "VOLUME", "NO_OF_TRADES": "TRADES", "DELIV_PER": "DELIV_PCT"}


def ist_now():
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)


def default_date():
    now = ist_now()
    d = now.date()
    if now.hour < 19:  # file usually not out before ~7pm IST
        d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def download(d: date, retries=3):
    import requests
    s = requests.Session()
    s.headers.update(HEADERS)
    try:
        s.get("https://www.nseindia.com", timeout=20)  # pick up cookies
    except Exception:
        pass
    for tmpl in URLS:
        url = tmpl.format(dmy=d.strftime("%d%m%Y"), ymd=d.strftime("%Y%m%d"))
        for i in range(retries):
            try:
                r = s.get(url, timeout=60)
                if r.status_code == 404:
                    print(f"404 {url}")
                    break
                r.raise_for_status()
                print(f"Downloaded {url} ({len(r.content)} bytes)")
                return r.content
            except Exception as e:
                print(f"attempt {i + 1} failed for {url}: {e}")
                time.sleep(3 * (i + 1))
    return None


def parse(raw: bytes) -> pd.DataFrame:
    if raw[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(raw))
        raw = z.read(z.namelist()[0])
    df = pd.read_csv(io.BytesIO(raw), skipinitialspace=True)
    df.columns = [c.strip() for c in df.columns]
    if "TckrSymb" in df.columns:  # UDiFF format (no delivery data)
        if "Sgmt" in df.columns:
            df = df[df["Sgmt"].eq("CM")]
        out = df.rename(columns=UDIFF_MAP)
        out["AVG_PRICE"] = (df["TtlTrfVal"] / df["TtlTradgVol"]).where(df["TtlTradgVol"] > 0)
        out["TURNOVER_LACS"] = df["TtlTrfVal"] / 1e5
        out["DELIV_QTY"] = pd.NA
        out["DELIV_PCT"] = pd.NA
    elif "SYMBOL" in df.columns:  # sec_bhavdata_full
        out = df.rename(columns=FULL_MAP)
    else:
        raise ValueError(f"Unrecognised bhav copy columns: {list(df.columns)[:8]}")
    out = out[COLS].copy()
    for c in ("SYMBOL", "SERIES"):
        out[c] = out[c].astype(str).str.strip()
    out["DATE"] = pd.to_datetime(out["DATE"], format="mixed").dt.strftime("%Y-%m-%d")
    for c in COLS[3:]:
        out[c] = pd.to_numeric(out[c].astype(str).str.strip().replace("-", None), errors="coerce")
    return out.reset_index(drop=True)


def validate(df: pd.DataFrame, expect: date = None):
    errs = []
    if len(df) < 1500:
        errs.append(f"too few rows: {len(df)}")
    dates = df["DATE"].unique()
    if len(dates) != 1:
        errs.append(f"expected 1 date, got {list(dates)}")
    elif expect and dates[0] != expect.isoformat():
        errs.append(f"file date {dates[0]} != requested {expect}")
    if df.duplicated(["DATE", "SYMBOL", "SERIES"]).any():
        errs.append("duplicate DATE/SYMBOL/SERIES rows")
    eq = df[df.SERIES == "EQ"]
    if eq.empty:
        errs.append("no EQ rows")
    else:
        if eq["CLOSE"].isna().any() or (eq["CLOSE"] <= 0).any():
            errs.append("bad EQ CLOSE values")
        if (eq["HIGH"] < eq["LOW"]).any():
            errs.append("HIGH < LOW in EQ rows")
        if ((eq["DELIV_PCT"] < 0) | (eq["DELIV_PCT"] > 100)).any():
            errs.append("DELIV_PCT out of range")
    return errs


def update_master(df: pd.DataFrame):
    DAILY.mkdir(parents=True, exist_ok=True)
    day = df["DATE"].iloc[0]
    df.to_csv(DAILY / f"bhav_{day}.csv.gz", index=False, compression="gzip")
    keep = df[df.SERIES.isin(MASTER_SERIES)]
    if MASTER.exists():
        m = pd.read_csv(MASTER)
        if day in set(m["DATE"]):
            print(f"{day} already in master; replacing that day's rows (idempotent).")
            m = m[m["DATE"] != day]
        m = pd.concat([m, keep], ignore_index=True)
    else:
        m = keep
    m = m.sort_values(["DATE", "SYMBOL", "SERIES"]).reset_index(drop=True)
    m.to_csv(MASTER, index=False)
    print(f"Master: {len(m)} rows, {m['DATE'].nunique()} days (added {len(keep)} for {day}).")


def export_sheets(df: pd.DataFrame):
    """Excel sheet (always) + Google Sheet (only if secrets are configured)."""
    day = df["DATE"].iloc[0]
    eq = df[df.SERIES == "EQ"].sort_values("TURNOVER_LACS", ascending=False)
    with pd.ExcelWriter(XLSX) as xw:
        eq.to_excel(xw, sheet_name="Latest_EQ", index=False)
        pd.read_csv(MASTER).groupby("DATE").agg(
            symbols=("SYMBOL", "count"), turnover_lacs=("TURNOVER_LACS", "sum")
        ).reset_index().to_excel(xw, sheet_name="Daily_Summary", index=False)
    print(f"Wrote {XLSX.name} (Latest_EQ for {day})")
    import os, json
    cred, sid = os.environ.get("GSHEET_CREDENTIALS"), os.environ.get("GSHEET_ID")
    if not (cred and sid):
        print("Google Sheets skipped (GSHEET_CREDENTIALS / GSHEET_ID not set).")
        return
    import gspread
    gc = gspread.service_account_from_dict(json.loads(cred))
    sh = gc.open_by_key(sid)
    try: ws = sh.worksheet("Latest_EQ")
    except gspread.WorksheetNotFound: ws = sh.add_worksheet("Latest_EQ", 1, 1)
    ws.clear()
    out = eq.astype(object).where(eq.notna(), "")
    ws.update([out.columns.tolist()] + out.values.tolist())
    print("Google Sheet updated.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="YYYY-MM-DD")
    ap.add_argument("--file", help="local bhav copy (csv or zip)")
    a = ap.parse_args()
    expect = date.fromisoformat(a.date) if a.date else None
    if a.file:
        raw = Path(a.file).read_bytes()
    else:
        expect = expect or default_date()
        if expect.weekday() >= 5:
            print(f"{expect} is a weekend; nothing to do.")
            return 0
        raw = download(expect)
        if raw is not None:
            RAW.mkdir(parents=True, exist_ok=True)
            ext = 'zip' if raw[:2] == b'PK' else 'csv'
            (RAW / f'nse_cm_{expect:%Y%m%d}.{ext}').write_bytes(raw)
        if raw is None:
            print(f"ERROR: no bhav copy for {expect} (holiday, not published yet, or NSE blocked us).")
            return 1
    df = parse(raw)
    errs = validate(df, expect if not a.file else None)
    if errs:
        print("VALIDATION FAILED:\n - " + "\n - ".join(errs))
        return 1
    update_master(df)
    export_sheets(df)
    return 0


if __name__ == "__main__":
    sys.exit(main())
