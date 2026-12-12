#!/usr/bin/env python3
"""Daily index capture and EOD strength analysis.

Reads the NSE 'PR' daily pack (contains pd<ddmmyy>.csv with ~139 index rows),
appends index values to data/index_master.csv, and writes data/daily_analysis.xlsx.

Windows (5/20/60 trading days) switch on automatically once enough history exists;
until then they show NOT AVAILABLE. Nothing is estimated or filled in.

Usage:
  python scripts/index_daily.py                   # latest trading day (IST)
  python scripts/index_daily.py --date 2026-12-03
  python scripts/index_daily.py --file path/to/PR031226.zip
"""
import argparse
import io
import sys
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_bhav as ub  # reuses headers, date logic, paths

DATA = ub.DATA
INDEX_MASTER = DATA / "index_master.csv"
ANALYSIS = DATA / "daily_analysis.xlsx"
BENCH = "Nifty 500"
NA = "NOT AVAILABLE"
WINDOWS = [5, 20, 60]  # trading days; weekly/monthly views build up over time
PR_URL = "https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/PR{dmy2}.zip"

# ---- Which indices to keep (edit this list any time) -------------------------
# Name must match NSE's name exactly (see the Excluded_Indices sheet for names).
CATEGORY = {}
for _cat, _names in {
    "Broad": ["Nifty 50", "Nifty Next 50", "Nifty 100", "Nifty 200", "Nifty 500",
              "NIFTY TOTAL MKT", "NIFTY LARGEMID250", "NIFTY MIDSML 400", "NIFTY500 MULTICAP",
              "Nifty500 Flexicap"],
    "Market-cap": ["NIFTY MIDCAP 150", "NIFTY MIDCAP 100", "Nifty Midcap 50", "NIFTY MID SELECT",
                   "NIFTY SMLCAP 50", "NIFTY SMLCAP 100", "NIFTY SMLCAP 250", "Nifty Smallcap 500",
                   "NIFTY MICROCAP250"],
    "Sector": ["Nifty IT", "Nifty Bank", "Nifty Pvt Bank", "Nifty PSU Bank", "Nifty Fin Service",
               "Nifty FinSerExBnk", "Nifty FinSrv25 50", "Nifty Realty", "Nifty Pharma",
               "NIFTY HEALTHCARE", "Nifty500 Health", "Nifty Auto", "Nifty Metal", "Nifty FMCG",
               "Nifty Energy", "NIFTY OIL AND GAS", "Nifty Media", "Nifty Serv Sector",
               "Nifty Chemicals", "Nifty Cement", "Nifty Capital Mkt", "Nifty Infra",
               "NIFTY CONSR DURBL", "Nifty Commodities", "Nifty Consumption"],
    "Thematic": ["Nifty MNC", "Nifty PSE", "Nifty CPSE", "NIFTY INDIA MFG", "Nifty Ind Defence",
                 "Nifty Ind Tourism", "NIFTY IND DIGITAL", "Nifty EV", "Nifty New Consump",
                 "Nifty Mobility", "Nifty Rural", "Nifty Trans Logis", "Nifty Housing",
                 "Nifty CoreHousing", "Nifty Multi Mfg", "Nifty Multi Infra", "Nifty Internet",
                 "Nifty Waves", "Nifty InfraLog", "Nifty RailwaysPSU", "NiftyConglomerate",
                 "Nifty GrowSect 15", "Nifty Tata 25 Cap", "Nifty MidSml Hlth", "Nifty MS Fin Serv",
                 "Nifty MS Ind Cons", "Nifty MS IT Telcm", "Nifty NonCyc Cons", "Nifty IPO"],
}.items():
    for _n in _names:
        CATEGORY[_n] = _cat
ICOLS = ["DATE", "INDEX", "PREV_CLOSE", "OPEN", "HIGH", "LOW", "CLOSE", "HI_52_WK", "LO_52_WK"]


def download_pr(d: date, retries=3, session=None):
    import requests
    s = session or requests.Session()
    s.headers.update(ub.HEADERS)
    if session is None:
        try:
            s.get("https://www.nseindia.com", timeout=20)
        except Exception:
            pass
    url = PR_URL.format(dmy2=d.strftime("%d%m%y"))
    for i in range(retries):
        try:
            r = s.get(url, timeout=90)
            if r.status_code == 404:
                print(f"404 {url}")
                return None
            r.raise_for_status()
            print(f"Downloaded {url} ({len(r.content)} bytes)")
            return r.content
        except Exception as e:
            print(f"attempt {i + 1} failed: {e}")
            ub.time.sleep(3 * (i + 1))
    return None


def read_pd(raw: bytes, d: date):
    """Return (kept index_df, stock_df, excluded index list) from a PR zip."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    name = next((n for n in z.namelist() if n.lower().startswith("pd") and n.lower().endswith(".csv")), None)
    if not name:
        raise ValueError(f"pd file not found in PR zip: {z.namelist()}")
    df = pd.read_csv(z.open(name), skipinitialspace=True)
    df.columns = [c.strip() for c in df.columns]
    for c in ["PREV_CL_PR", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "HI_52_WK", "LO_52_WK"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["SECURITY"] = df["SECURITY"].astype(str).str.strip()
    idx = df[df["MKT"].astype(str).str.strip() == "Y"].copy()
    idx = idx.rename(columns={"SECURITY": "INDEX", "PREV_CL_PR": "PREV_CLOSE", "OPEN_PRICE": "OPEN",
                              "HIGH_PRICE": "HIGH", "LOW_PRICE": "LOW", "CLOSE_PRICE": "CLOSE"})
    idx["DATE"] = d.isoformat()
    idx = idx[ICOLS].drop_duplicates(["DATE", "INDEX"])
    excluded = idx[~idx["INDEX"].isin(CATEGORY)][["INDEX", "CLOSE"]].reset_index(drop=True)
    idx = idx[idx["INDEX"].isin(CATEGORY)].copy()
    idx.insert(2, "CATEGORY", idx["INDEX"].map(CATEGORY))
    stk = df[(df["MKT"].astype(str).str.strip() == "N") & (df["SERIES"].astype(str).str.strip() == "EQ")].copy()
    return idx, stk, excluded


def update_index_master(idx: pd.DataFrame):
    if INDEX_MASTER.exists():
        m = pd.read_csv(INDEX_MASTER)
        m = m[m["DATE"] != idx["DATE"].iloc[0]]
        m = pd.concat([m, idx], ignore_index=True)
    else:
        m = idx
    m = m.sort_values(["DATE", "INDEX"]).reset_index(drop=True)
    m.to_csv(INDEX_MASTER, index=False)
    print(f"index_master: {len(m)} rows, {m['DATE'].nunique()} days")
    return m


def index_strength(m: pd.DataFrame, day: str) -> pd.DataFrame:
    dates = sorted(m["DATE"].unique())
    today = m[m["DATE"] == day].set_index("INDEX")
    closes = m.pivot(index="DATE", columns="INDEX", values="CLOSE").sort_index()
    out = pd.DataFrame(index=today.index)
    out["CATEGORY"] = today["CATEGORY"]
    out["CLOSE"] = today["CLOSE"]
    out["1D_%"] = (today["CLOSE"] / today["PREV_CLOSE"] - 1) * 100  # uses file's own previous close
    bench_1d = out["1D_%"].get(BENCH)
    out[f"1D_vs_{BENCH}_pp"] = out["1D_%"] - bench_1d if bench_1d is not None else pd.NA
    pos = dates.index(day)
    for w in WINDOWS:
        if pos >= w:
            base = closes.iloc[pos - w]
            ret = (closes.iloc[pos] / base - 1) * 100
            out[f"{w}D_%"] = ret
            out[f"{w}D_vs_{BENCH}_pp"] = ret - ret.get(BENCH, float("nan"))
        else:
            out[f"{w}D_%"] = NA
            out[f"{w}D_vs_{BENCH}_pp"] = NA
    out["PCT_FROM_52W_HIGH"] = (today["CLOSE"] / today["HI_52_WK"].where(today["HI_52_WK"] > 0) - 1) * 100
    out["RANK_1D_vs_BENCH"] = out[f"1D_vs_{BENCH}_pp"].rank(ascending=False, method="min")
    out["RANK_IN_CATEGORY"] = out.groupby("CATEGORY")[f"1D_vs_{BENCH}_pp"].rank(ascending=False, method="min")
    order = {"Broad": 0, "Market-cap": 1, "Sector": 2, "Thematic": 3}
    out = out.reset_index()
    out["_o"] = out["CATEGORY"].map(order)
    return out.sort_values(["_o", "RANK_IN_CATEGORY"]).drop(columns="_o")


def breadth(stk: pd.DataFrame, day: str) -> pd.DataFrame:
    adv = int((stk["CLOSE_PRICE"] > stk["PREV_CL_PR"]).sum())
    dec = int((stk["CLOSE_PRICE"] < stk["PREV_CL_PR"]).sum())
    unch = int((stk["CLOSE_PRICE"] == stk["PREV_CL_PR"]).sum())
    hi = stk["HI_52_WK"].where(stk["HI_52_WK"] > 0)
    near = int((stk["CLOSE_PRICE"] >= 0.95 * hi).sum())
    rows = [
        ("Date", day),
        ("EQ stocks traded", len(stk)),
        ("Advances", adv),
        ("Declines", dec),
        ("Unchanged", unch),
        ("Advance/Decline ratio", round(adv / dec, 2) if dec else NA),
        ("Stocks within 5% of 52W high", near),
        ("Note", "52W high/low are not adjusted for splits/bonus/rights (per NSE)."),
    ]
    return pd.DataFrame(rows, columns=["Metric", "Value"])


def status(m: pd.DataFrame) -> pd.DataFrame:
    n = m["DATE"].nunique()
    rows = [("Trading days of index history", n), ("First date", m["DATE"].min()), ("Last date", m["DATE"].max())]
    for w in WINDOWS:
        rows.append((f"{w}-day measures", "ACTIVE" if n > w else f"NOT AVAILABLE (needs {w + 1} days, have {n})"))
    return pd.DataFrame(rows, columns=["Item", "Status"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--file")
    a = ap.parse_args()
    d = date.fromisoformat(a.date) if a.date else ub.default_date()
    if a.file:
        raw = Path(a.file).read_bytes()
    else:
        if d.weekday() >= 5:
            print(f"{d} is a weekend; nothing to do.")
            return 0
        raw = download_pr(d)
        if raw is None:
            print(f"ERROR: could not get PR pack for {d}.")
            return 1
        ub.RAW.mkdir(parents=True, exist_ok=True)
        (ub.RAW / f"PR{d:%d%m%y}.zip").write_bytes(raw)
    idx, stk, excluded = read_pd(raw, d)
    if len(idx) < 50 or BENCH not in set(idx["INDEX"]):
        print(f"ERROR: index data looks wrong ({len(idx)} rows, benchmark present: {BENCH in set(idx['INDEX'])}).")
        return 1
    m = update_index_master(idx)
    day = d.isoformat()
    with pd.ExcelWriter(ANALYSIS) as xw:
        index_strength(m, day).to_excel(xw, sheet_name="Index_Strength", index=False)
        breadth(stk, day).to_excel(xw, sheet_name="Market_Breadth", index=False)
        status(m).to_excel(xw, sheet_name="Data_Status", index=False)
        excluded.to_excel(xw, sheet_name="Excluded_Indices", index=False)
    print(f"Wrote {ANALYSIS.name} for {day}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
