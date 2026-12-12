#!/usr/bin/env python3
"""Build current, ISIN-verified membership for NSE sector indices.

Constituent membership and weights are read from official NSE Indices CSV files.
The snapshot is effective from the latest completed EOD date only; it is not
backfilled across earlier dates because historical reconstitution dates are not
inferred from a current constituent file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "data/reference/security_master.csv"
INDEX_PATH = ROOT / "data/index_master.csv"
PRICE_PATH = ROOT / "data/normalized/security_prices.parquet"
OUTPUT_PATH = ROOT / "data/reference/verified_index_membership.csv"
QUARANTINE_PATH = ROOT / "data/reference/index_membership_quarantine.csv"
REPORT_PATH = ROOT / "data/reference/index_membership_build_report.json"
MANIFEST_PATH = ROOT / "data/reference/index_membership_source_manifest.json"

BASE_URLS = [
    "https://www.niftyindices.com/IndexConstituent/",
    "https://nsearchives.nseindia.com/content/indices/",
]

# Filenames are tried in order. A successful CSV must contain ISIN Code and a
# constituent identifier; unsupported or changed filenames are reported.
INDEX_CSV_CANDIDATES = {
    "Nifty Auto": ["ind_niftyauto_list.csv"],
    "Nifty Bank": ["ind_niftybank_list.csv"],
    "Nifty Capital Mkt": ["ind_niftycapitalmarket_list.csv"],
    "Nifty Commodities": ["ind_niftycommodities_list.csv"],
    "Nifty Chemicals": ["ind_niftychemicals_list.csv"],
    "Nifty Cement": ["ind_niftycement_list.csv"],
    "Nifty Consumption": ["ind_niftyconsumption_list.csv"],
    "NIFTY CONSR DURBL": ["ind_niftyconsumerdurables_list.csv"],
    "Nifty Energy": ["ind_niftyenergy_list.csv"],
    "Nifty Fin Service": ["ind_niftyfinservice_list.csv", "ind_niftyfinancialservices_list.csv"],
    "Nifty FinSerExBnk": ["ind_niftyfinserexbank_list.csv", "ind_niftyfinancialservicesexbank_list.csv"],
    "Nifty FinSrv25 50": ["ind_niftyfinserv25-50_list.csv", "ind_niftyfinancialservices25-50_list.csv"],
    "Nifty FMCG": ["ind_niftyfmcg_list.csv"],
    "NIFTY HEALTHCARE": ["ind_niftyhealthcare_list.csv"],
    "Nifty500 Health": ["ind_nifty500healthcare_list.csv", "ind_nifty500health_list.csv"],
    "Nifty Infra": ["ind_niftyinfra_list.csv", "ind_niftyinfrastructure_list.csv"],
    "Nifty IT": ["ind_niftyit_list.csv"],
    "Nifty Media": ["ind_niftymedia_list.csv"],
    "Nifty Metal": ["ind_niftymetal_list.csv"],
    "NIFTY OIL AND GAS": ["ind_niftyoilgas_list.csv", "ind_niftyoilgas_list.csv"],
    "Nifty Pharma": ["ind_niftypharma_list.csv"],
    "Nifty PSU Bank": ["ind_niftypsubank_list.csv", "ind_niftypsubank_list.csv"],
    "Nifty Pvt Bank": ["ind_niftypvtbank_list.csv", "ind_niftyprivatebank_list.csv"],
    "Nifty Realty": ["ind_niftyrealty_list.csv"],
    "Nifty Serv Sector": ["ind_niftyservicesector_list.csv", "ind_niftyservsector_list.csv"],
}

def text_value(value):
    return "" if pd.isna(value) else str(value).strip()


def header_key(value):
    return re.sub(r"[^A-Z0-9]+", "", text_value(value).upper())


def find_column(frame, aliases):
    lookup = {header_key(col): col for col in frame.columns}
    for alias in aliases:
        if header_key(alias) in lookup:
            return lookup[header_key(alias)]
    return None


def parse_weight(value):
    raw = text_value(value).replace(",", "").replace("%", "")
    if not raw:
        return pd.NA
    try:
        return float(raw)
    except ValueError:
        return pd.NA


def make_session():
    session = requests.Session()
    retry = Retry(total=3, connect=3, read=3, backoff_factor=0.5,
                  status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=frozenset(["GET"]))
    adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=8)
    session.mount("https://", adapter)
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
        "Accept": "text/csv,text/plain,application/json,*/*",
        "Referer": "https://www.niftyindices.com/",
        "Cache-Control": "no-cache",
    })
    try:
        session.get("https://www.niftyindices.com/", timeout=20)
    except requests.RequestException:
        pass
    return session


def download_index_file(index_name, filenames):
    session = make_session()
    errors = []
    for filename in filenames:
        for base in BASE_URLS:
            url = base + filename
            try:
                response = session.get(url, timeout=(10, 35))
                if response.status_code != 200 or not response.content:
                    errors.append(f"{url}: HTTP {response.status_code}")
                    continue
                try:
                    frame = pd.read_csv(BytesIO(response.content), dtype=str, keep_default_na=False)
                except Exception as exc:
                    errors.append(f"{url}: CSV parse {type(exc).__name__}")
                    continue
                isin_col = find_column(frame, ["ISIN Code", "ISIN", "ISIN Number", "ISIN_NUMBER"])
                symbol_col = find_column(frame, ["Symbol", "Scrip Code", "Security Code"])
                if isin_col is None or symbol_col is None:
                    errors.append(f"{url}: required ISIN/symbol columns not found")
                    continue
                frame["_ISIN"] = frame[isin_col].map(text_value).str.upper()
                frame["_SYMBOL"] = frame[symbol_col].map(text_value)
                weight_col = find_column(frame, ["Weightage", "Weightage (%)", "Weight (%)", "Weight"])
                frame["_WEIGHT"] = frame[weight_col].map(parse_weight) if weight_col else pd.NA
                frame = frame[frame["_ISIN"].ne("")].copy()
                if frame.empty:
                    errors.append(f"{url}: no rows with ISIN")
                    continue
                return index_name, frame, url, hashlib.sha256(response.content).hexdigest(), errors
            except requests.RequestException as exc:
                errors.append(f"{url}: {type(exc).__name__}: {exc}")
    return index_name, None, "", "", errors


def build_membership(master, index_history, downloads, as_of_date):
    required_master = {"SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE", "LISTING_SEGMENT",
                       "EXCHANGE_SECURITY_CODE", "LISTING_STATUS", "VERIFICATION_STATUS",
                       "EFFECTIVE_FROM", "EFFECTIVE_TO"}
    if required_master - set(master.columns):
        raise ValueError(f"Security master missing: {sorted(required_master - set(master.columns))}")
    active = master[
        master["EXCHANGE"].astype(str).str.upper().eq("NSE") &
        master["LISTING_SEGMENT"].astype(str).str.upper().eq("MAIN_BOARD") &
        master["LISTING_STATUS"].astype(str).str.upper().eq("ACTIVE") &
        master["VERIFICATION_STATUS"].astype(str).str.upper().eq("VERIFIED")
    ].copy()
    active["ISIN"] = active["ISIN"].map(text_value).str.upper()
    active["EFFECTIVE_FROM"] = pd.to_datetime(active["EFFECTIVE_FROM"], errors="coerce")
    active["EFFECTIVE_TO"] = pd.to_datetime(active["EFFECTIVE_TO"], errors="coerce")
    active = active[(active["EFFECTIVE_FROM"] <= pd.Timestamp(as_of_date)) &
                    (active["EFFECTIVE_TO"].isna() | (active["EFFECTIVE_TO"] >= pd.Timestamp(as_of_date)))]
    rows, quarantine, index_reports = [], [], []
    index_names = sorted(index_history.loc[
        index_history["CATEGORY"].astype(str).str.strip().str.lower().eq("sector"), "INDEX"
    ].dropna().astype(str).unique().tolist())
    for index_name in index_names:
        downloaded = downloads.get(index_name)
        if not downloaded or downloaded[0] is None:
            errors = downloaded[3] if downloaded else ["No constituent URL mapping"]
            index_reports.append({"INDEX": index_name, "STATUS": "UNAVAILABLE", "ERRORS": errors})
            continue
        frame, url, digest = downloaded[0], downloaded[1], downloaded[2]
        if frame["_ISIN"].duplicated(keep=False).any():
            dup = frame[frame["_ISIN"].duplicated(keep=False)]
            for item in dup.to_dict(orient="records"):
                quarantine.append({"INDEX": index_name, "ISIN": item["_ISIN"],
                                   "SYMBOL": item["_SYMBOL"], "REASON": "DUPLICATE_ISIN_IN_OFFICIAL_CONSTITUENT_FILE",
                                   "SOURCE": url})
            frame = frame.drop_duplicates("_ISIN", keep=False)
        matched = 0
        for item in frame.to_dict(orient="records"):
            isin = item["_ISIN"]
            candidates = active[active["ISIN"].eq(isin)]
            if len(candidates) != 1:
                quarantine.append({
                    "INDEX": index_name, "ISIN": isin, "SYMBOL": item["_SYMBOL"],
                    "REASON": "NO_VERIFIED_ACTIVE_NSE_MAINBOARD_MATCH" if candidates.empty
                              else "AMBIGUOUS_VERIFIED_NSE_MAINBOARD_MATCH",
                    "SOURCE": url,
                })
                continue
            security = candidates.iloc[0]
            rows.append({
                "INDEX": index_name, "CATEGORY": "Sector",
                "SECURITY_ID": security["SECURITY_ID"], "LISTING_ID": security["LISTING_ID"],
                "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD",
                "EXCHANGE_SECURITY_CODE": security["EXCHANGE_SECURITY_CODE"],
                "ISIN": isin, "SYMBOL": item["_SYMBOL"], "WEIGHT": item["_WEIGHT"],
                "EFFECTIVE_FROM": as_of_date, "EFFECTIVE_TO": "",
                "EFFECTIVE_DATE_BASIS": "CURRENT_CONSTITUENT_SNAPSHOT_AS_OF_LATEST_COMPLETED_EOD",
                "VERIFICATION_STATUS": "VERIFIED",
                "SOURCE": f"{url}#sha256={digest}",
            })
            matched += 1
        index_reports.append({
            "INDEX": index_name, "STATUS": "DOWNLOADED",
            "SOURCE_URL": url, "SOURCE_SHA256": digest,
            "SOURCE_CONSTITUENTS": int(len(frame)), "VERIFIED_MATCHES": matched,
        })
    membership = pd.DataFrame(rows, columns=[
        "INDEX", "CATEGORY", "SECURITY_ID", "LISTING_ID", "EXCHANGE", "LISTING_SEGMENT",
        "EXCHANGE_SECURITY_CODE", "ISIN", "SYMBOL", "WEIGHT", "EFFECTIVE_FROM", "EFFECTIVE_TO",
        "EFFECTIVE_DATE_BASIS", "VERIFICATION_STATUS", "SOURCE",
    ])
    if not membership.empty:
        membership = membership.drop_duplicates(["INDEX", "SECURITY_ID"])
        membership = membership.sort_values(["INDEX", "WEIGHT"], ascending=[True, False], na_position="last")
    return membership, pd.DataFrame(quarantine, columns=[
        "INDEX", "ISIN", "SYMBOL", "REASON", "SOURCE",
    ]), index_reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master", default=str(MASTER_PATH))
    parser.add_argument("--index-history", default=str(INDEX_PATH))
    parser.add_argument("--prices", default=str(PRICE_PATH))
    parser.add_argument("--output", default=str(OUTPUT_PATH))
    parser.add_argument("--quarantine", default=str(QUARANTINE_PATH))
    parser.add_argument("--report", default=str(REPORT_PATH))
    parser.add_argument("--manifest", default=str(MANIFEST_PATH))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-indexes", type=int, default=0,
                        help="Optional diagnostic cap; zero processes every sector index")
    args = parser.parse_args()
    master = pd.read_csv(args.master, dtype=str, keep_default_na=False)
    index_history = pd.read_csv(args.index_history, dtype=str, keep_default_na=False)
    if Path(args.prices).exists():
        price_dates = pd.read_parquet(args.prices, columns=["TRADE_DATE"])["TRADE_DATE"]
        as_of = pd.to_datetime(price_dates, errors="coerce").dropna().max().date().isoformat()
    else:
        as_of = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    names = sorted(index_history.loc[
        index_history["CATEGORY"].astype(str).str.strip().str.lower().eq("sector"), "INDEX"
    ].dropna().astype(str).unique().tolist())
    if args.max_indexes and args.max_indexes > 0:
        names = names[:args.max_indexes]
    downloads = {}
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {}
        for name in names:
            candidates = INDEX_CSV_CANDIDATES.get(name, [])
            futures[pool.submit(download_index_file, name, candidates)] = name
        for future in as_completed(futures):
            name, frame, url, digest, errors = future.result()
            downloads[name] = (frame, url, digest, errors)
    membership, quarantine, index_reports = build_membership(master, index_history, downloads, as_of)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    membership.to_csv(args.output, index=False)
    quarantine.to_csv(args.quarantine, index=False)
    report = {
        "as_of_date": as_of,
        "sector_indexes_in_master": len(names),
        "indexes_downloaded": sum(1 for x in index_reports if x["STATUS"] == "DOWNLOADED"),
        "indexes_unavailable": sum(1 for x in index_reports if x["STATUS"] == "UNAVAILABLE"),
        "verified_membership_rows": int(len(membership)),
        "unique_verified_securities": int(membership["SECURITY_ID"].nunique()) if not membership.empty else 0,
        "quarantined_rows": int(len(quarantine)),
        "indexes": index_reports,
    }
    Path(args.report).write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    Path(args.manifest).write_text(json.dumps({
        "as_of_date": as_of, "index_sources": index_reports,
        "snapshot_basis": "CURRENT CONSTITUENTS ONLY; NOT BACKFILLED TO EARLIER DATES",
    }, indent=2, default=str), encoding="utf-8")
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
