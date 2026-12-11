#!/usr/bin/env python3
"""Build point-in-time company industry classifications from official BSE metadata.

BSE's ListofScripData endpoint validates the active exchange code+ISIN pair.
ComHeadernew supplies the four-level classification fields. Only exact code and
ISIN matches are promoted. Missing/ambiguous records remain quarantined.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "data/reference/security_master.csv"
INDEX_PATH = ROOT / "data/index_master.csv"
OUTPUT_PATH = ROOT / "data/reference/verified_security_classification.csv"
BENCHMARK_PATH = ROOT / "data/reference/group_benchmark_mapping.csv"
QUARANTINE_PATH = ROOT / "data/reference/classification_quarantine.csv"
UNMAPPED_PATH = ROOT / "data/reference/unmapped_sector_labels.csv"
REPORT_PATH = ROOT / "data/reference/classification_build_report.json"
SOURCE_MANIFEST_PATH = ROOT / "data/reference/classification_source_manifest.json"

BSE_API = "https://api.bseindia.com/BseIndiaAPI/api"
BSE_LIST_URL = f"{BSE_API}/ListofScripData/w"
BSE_META_URL = f"{BSE_API}/ComHeadernew/w"
THREAD_LOCAL = threading.local()

# Only direct sector-index relationships are mapped. A sector without a
# corresponding sector index is retained in classification but not ranked
# against an unrelated benchmark.
BENCHMARK_CROSSWALK = {
    "AUTOMOBILE AND AUTO COMPONENTS": "Nifty Auto",
    "AUTOMOBILES": "Nifty Auto",
    "AUTO": "Nifty Auto",
    "AUTO COMPONENTS": "Nifty Auto",
    "BANKING": "Nifty Bank",
    "BANKS": "Nifty Bank",
    "PRIVATE BANKS": "Nifty Pvt Bank",
    "PUBLIC SECTOR BANKS": "Nifty PSU Bank",
    "PSU BANKS": "Nifty PSU Bank",
    "CAPITAL MARKETS": "Nifty Capital Mkt",
    "CHEMICALS": "Nifty Chemicals",
    "CEMENT AND BUILDING MATERIALS": "Nifty Cement",
    "CEMENT": "Nifty Cement",
    "CONSUMER DURABLES": "NIFTY CONSR DURBL",
    "CONSUMER SERVICES": "Nifty Serv Sector",
    "CONSUMPTION": "Nifty Consumption",
    "FINANCIAL SERVICES": "Nifty Fin Service",
    "FINANCIAL SERVICES EX-BANK": "Nifty FinSerExBnk",
    "FINANCIAL SERVICES EX BANK": "Nifty FinSerExBnk",
    "FAST MOVING CONSUMER GOODS": "Nifty FMCG",
    "FMCG": "Nifty FMCG",
    "HEALTHCARE": "NIFTY HEALTHCARE",
    "INFORMATION TECHNOLOGY": "Nifty IT",
    "MEDIA AND ENTERTAINMENT": "Nifty Media",
    "MEDIA ENTERTAINMENT AND PUBLICATION": "Nifty Media",
    "MEDIA": "Nifty Media",
    "METALS AND MINING": "Nifty Metal",
    "METALS & MINING": "Nifty Metal",
    "OIL GAS AND CONSUMABLE FUELS": "NIFTY OIL AND GAS",
    "OIL, GAS AND CONSUMABLE FUELS": "NIFTY OIL AND GAS",
    "PHARMACEUTICALS": "Nifty Pharma",
    "POWER": "Nifty Energy",
    "REALTY": "Nifty Realty",
    "REAL ESTATE": "Nifty Realty",
    "INFRASTRUCTURE": "Nifty Infra",
    "CONSTRUCTION": "Nifty Infra",
    "INSURANCE": "Nifty Fin Service",
    "NBFC": "Nifty FinSerExBnk",
    "NON-BANKING FINANCIAL COMPANIES": "Nifty FinSerExBnk",
}


def text_value(value):
    return "" if pd.isna(value) else str(value).strip()


def slug(value):
    value = text_value(value).upper()
    return re.sub(r"_+", "_", re.sub(r"[^A-Z0-9]+", "_", value)).strip("_")


def normalize_sector_label(value):
    return re.sub(r"\s+", " ", text_value(value)).strip().upper()


def benchmark_for_sector(sector_label):
    return BENCHMARK_CROSSWALK.get(normalize_sector_label(sector_label), "")


def _session():
    session = requests.Session()
    retry = Retry(total=3, connect=3, read=3, backoff_factor=0.5,
                  status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=frozenset(["GET"]))
    adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=8)
    session.mount("https://", adapter)
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.bseindia.com/",
        "Origin": "https://www.bseindia.com",
    })
    try:
        session.get("https://www.bseindia.com/", timeout=20)
    except requests.RequestException:
        pass
    return session


def get_session():
    if not hasattr(THREAD_LOCAL, "session"):
        THREAD_LOCAL.session = _session()
    return THREAD_LOCAL.session


def fetch_bse_active_list():
    session = _session()
    response = session.get(
        BSE_LIST_URL,
        params={"Group": "", "scripcode": "", "industry": "", "segment": "Equity", "status": "Active"},
        timeout=60,
    )
    response.raise_for_status()
    data = response.json()
    if isinstance(data, dict) and "Table" in data:
        data = data["Table"]
    if not isinstance(data, list) or not data:
        raise ValueError("BSE ListofScripData did not return an active equity list")
    frame = pd.DataFrame(data)
    required = {"SCRIP_CD", "ISIN_NUMBER"}
    if required - set(frame.columns):
        raise ValueError(f"BSE active list lacks {sorted(required - set(frame.columns))}")
    frame["SCRIP_CD"] = frame["SCRIP_CD"].map(text_value)
    frame["ISIN_NUMBER"] = frame["ISIN_NUMBER"].map(text_value).str.upper()
    frame = frame[frame["SCRIP_CD"].ne("") & frame["ISIN_NUMBER"].ne("")]
    if frame.empty:
        raise ValueError("BSE active list has no rows with both scrip code and ISIN")
    return frame, hashlib.sha256(response.content).hexdigest()


def fetch_equity_meta(code):
    session = get_session()
    response = session.get(
        BSE_META_URL,
        params={"quotetype": "EQ", "scripcode": code, "seriesid": ""},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, str):
        payload = json.loads(payload)
    if isinstance(payload, dict) and isinstance(payload.get("Header"), dict):
        payload = payload["Header"]
    if not isinstance(payload, dict):
        raise ValueError("BSE ComHeadernew response is not a JSON object")
    return payload, hashlib.sha256(response.content).hexdigest()


def classify_bse_listing(row):
    code, isin = row["EXCHANGE_SECURITY_CODE"], row["ISIN"]
    try:
        meta, digest = fetch_equity_meta(code)
        time.sleep(0.35)
        meta_code = text_value(meta.get("SecurityCode") or meta.get("SCRIP_CD"))
        meta_isin = text_value(meta.get("ISIN") or meta.get("ISIN_NUMBER")).upper()
        if meta_code != code:
            return None, {"SECURITY_ID": isin, "EXCHANGE_SECURITY_CODE": code,
                          "QUARANTINE_REASON": "BSE_META_SECURITY_CODE_MISMATCH"}
        if meta_isin != isin:
            return None, {"SECURITY_ID": isin, "EXCHANGE_SECURITY_CODE": code,
                          "QUARANTINE_REASON": "BSE_META_ISIN_MISMATCH"}
        sector_label = text_value(meta.get("IndustryNew"))
        macro_sector = text_value(meta.get("Sector"))
        industry_label = text_value(meta.get("IGroup"))
        basic_label = text_value(meta.get("ISubGroup"))
        if not sector_label or not industry_label:
            return None, {"SECURITY_ID": isin, "EXCHANGE_SECURITY_CODE": code,
                          "QUARANTINE_REASON": "BSE_META_CLASSIFICATION_FIELDS_MISSING"}
        return {
            "SECURITY_ID": isin,
            "SECTOR_ID": slug(sector_label),
            "INDUSTRY_ID": slug(industry_label),
            "BASIC_INDUSTRY_ID": slug(basic_label),
            "MACRO_ECONOMIC_SECTOR": macro_sector,
            "SECTOR_LABEL": sector_label,
            "INDUSTRY_LABEL": industry_label,
            "BASIC_INDUSTRY_LABEL": basic_label,
            "THEME_IDS": "",
            "MARKET_CAP_GROUP": "",
            "EFFECTIVE_FROM": row["AS_OF_DATE"],
            "EFFECTIVE_TO": "",
            "VERIFICATION_STATUS": "VERIFIED",
            "SOURCE": f"BSE ComHeadernew API; code={code}; response_sha256={digest}",
            "CLASSIFICATION_LEVEL": "BSE FOUR-LEVEL COMPANY CLASSIFICATION",
        }, None
    except Exception as exc:
        return None, {"SECURITY_ID": isin, "EXCHANGE_SECURITY_CODE": code,
                      "QUARANTINE_REASON": f"BSE_META_FETCH_OR_PARSE_ERROR: {type(exc).__name__}: {exc}"}


def build_classification(master, active_list, index_history, as_of_date, existing=None,
                         refresh=False, workers=4, max_records=0):
    required_master = {"SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE", "LISTING_SEGMENT",
                       "EXCHANGE_SECURITY_CODE", "LISTING_STATUS", "VERIFICATION_STATUS", "EFFECTIVE_FROM"}
    if required_master - set(master.columns):
        raise ValueError(f"Security master missing {sorted(required_master - set(master.columns))}")
    active = active_list[["SCRIP_CD", "ISIN_NUMBER"]].drop_duplicates()
    active_pairs = set(zip(active["SCRIP_CD"], active["ISIN_NUMBER"]))
    bse = master[
        master["EXCHANGE"].astype(str).str.upper().eq("BSE") &
        master["LISTING_SEGMENT"].astype(str).str.upper().eq("MAIN_BOARD") &
        master["LISTING_STATUS"].astype(str).str.upper().eq("ACTIVE") &
        master["VERIFICATION_STATUS"].astype(str).str.upper().eq("VERIFIED")
    ].copy()
    bse["EXCHANGE_SECURITY_CODE"] = bse["EXCHANGE_SECURITY_CODE"].map(text_value)
    bse["ISIN"] = bse["ISIN"].map(text_value).str.upper()
    bse = bse.sort_values(["SECURITY_ID", "EFFECTIVE_FROM"]).drop_duplicates("SECURITY_ID", keep="last")
    bse["AS_OF_DATE"] = as_of_date
    existing = existing if existing is not None else pd.DataFrame()
    current_security_ids = set(master.loc[
        master["LISTING_SEGMENT"].astype(str).str.upper().eq("MAIN_BOARD") &
        master["VERIFICATION_STATUS"].astype(str).str.upper().eq("VERIFIED"), "SECURITY_ID"
    ].astype(str))
    cached = {}
    if not refresh and not existing.empty:
        verified = existing[
            existing["VERIFICATION_STATUS"].astype(str).str.upper().eq("VERIFIED") &
            existing["SECURITY_ID"].astype(str).isin(current_security_ids)
        ]
        for _, row in verified.iterrows():
            if text_value(row.get("SOURCE")).startswith("BSE ComHeadernew API"):
                cached[row["SECURITY_ID"]] = row.to_dict()
    to_fetch, quarantine = [], []
    for row in bse.to_dict(orient="records"):
        isin, code = row["ISIN"], row["EXCHANGE_SECURITY_CODE"]
        if isin in cached:
            continue
        if (code, isin) not in active_pairs:
            quarantine.append({"SECURITY_ID": isin, "EXCHANGE_SECURITY_CODE": code,
                               "QUARANTINE_REASON": "BSE_LIST_SCRIP_API_DID_NOT_CONFIRM_ACTIVE_CODE_ISIN_PAIR"})
            continue
        to_fetch.append(row)
    if max_records and max_records > 0:
        to_fetch = to_fetch[:max_records]
    fetched = []
    with ThreadPoolExecutor(max_workers=max(1, int(workers))) as pool:
        futures = {pool.submit(classify_bse_listing, row): row for row in to_fetch}
        for future in as_completed(futures):
            classification, issue = future.result()
            if classification is not None:
                fetched.append(classification)
            if issue is not None:
                quarantine.append(issue)
    classification_rows = list(cached.values()) + fetched
    classifications = pd.DataFrame(classification_rows)
    if not classifications.empty:
        classifications = classifications.drop_duplicates("SECURITY_ID", keep="last")
    index_names = set()
    if not index_history.empty and {"INDEX", "CATEGORY"}.issubset(index_history.columns):
        index_names = set(index_history.loc[
            index_history["CATEGORY"].astype(str).str.lower().eq("sector"), "INDEX"
        ].astype(str))
    mapping_rows, unmapped = [], []
    for label in sorted(set(classifications.get("SECTOR_LABEL", pd.Series(dtype=str)).dropna().astype(str))):
        benchmark = benchmark_for_sector(label)
        if benchmark and benchmark in index_names:
            mapping_rows.append({
                "GROUP_TYPE": "SECTOR", "GROUP_ID": slug(label), "BENCHMARK_INDEX": benchmark,
                "EFFECTIVE_FROM": as_of_date, "EFFECTIVE_TO": "",
                "SOURCE": "BSE ComHeadernew four-level classification + explicit NSE sector-index crosswalk",
                "VERIFICATION_STATUS": "VERIFIED",
            })
        else:
            unmapped.append({
                "SECTOR_LABEL": label, "SECTOR_ID": slug(label),
                "PROPOSED_BENCHMARK": benchmark,
                "REASON": "NO_DIRECT_MATCHING_SECTOR_INDEX_IN_CURRENT_INDEX_MASTER" if not benchmark
                          else "CROSSWALK_BENCHMARK_NOT_PRESENT_IN_INDEX_HISTORY",
            })
    quarantine_frame = pd.DataFrame(quarantine)
    unmapped_frame = pd.DataFrame(unmapped)
    mapping_frame = pd.DataFrame(mapping_rows, columns=[
        "GROUP_TYPE", "GROUP_ID", "BENCHMARK_INDEX", "EFFECTIVE_FROM", "EFFECTIVE_TO",
        "SOURCE", "VERIFICATION_STATUS",
    ])
    return classifications, mapping_frame, quarantine_frame, unmapped_frame, {
        "bse_active_list_rows": int(len(active)),
        "bse_mainboard_verified_master_rows": int(len(bse)),
        "cached_classifications": int(len(cached)),
        "new_classifications_requested": int(len(to_fetch)),
        "verified_classifications": int(len(classifications)),
        "quarantined_classifications": int(len(quarantine_frame)),
        "mapped_sector_labels": int(len(mapping_frame)),
        "unmapped_sector_labels": int(len(unmapped_frame)),
        "sector_labels": sorted(classifications.get("SECTOR_LABEL", pd.Series(dtype=str)).dropna().astype(str).unique().tolist()),
        "industry_labels": sorted(classifications.get("INDUSTRY_LABEL", pd.Series(dtype=str)).dropna().astype(str).unique().tolist()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master", default=str(MASTER_PATH))
    parser.add_argument("--index-history", default=str(INDEX_PATH))
    parser.add_argument("--output", default=str(OUTPUT_PATH))
    parser.add_argument("--benchmark-output", default=str(BENCHMARK_PATH))
    parser.add_argument("--quarantine", default=str(QUARANTINE_PATH))
    parser.add_argument("--unmapped", default=str(UNMAPPED_PATH))
    parser.add_argument("--report", default=str(REPORT_PATH))
    parser.add_argument("--source-manifest", default=str(SOURCE_MANIFEST_PATH))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-records", type=int, default=0,
                        help="Optional diagnostic cap; zero processes all eligible BSE securities")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    master = pd.read_csv(args.master, dtype=str, keep_default_na=False)
    index_history = pd.read_csv(args.index_history, dtype=str, keep_default_na=False)
    existing = pd.read_csv(args.output, dtype=str, keep_default_na=False) if Path(args.output).exists() else pd.DataFrame()
    as_of = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    active_list, active_hash = fetch_bse_active_list()
    classifications, mapping, quarantine, unmapped, report = build_classification(
        master, active_list, index_history, as_of, existing, args.refresh, args.workers, args.max_records
    )
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    classifications.to_csv(args.output, index=False)
    mapping.to_csv(args.benchmark_output, index=False)
    quarantine.to_csv(args.quarantine, index=False)
    unmapped.to_csv(args.unmapped, index=False)
    report["as_of_date"] = as_of
    report["bse_active_list_sha256"] = active_hash
    report["bse_active_list_url"] = BSE_LIST_URL
    report["bse_metadata_url"] = BSE_META_URL
    Path(args.report).write_text(json.dumps(report, indent=2), encoding="utf-8")
    Path(args.source_manifest).write_text(json.dumps({
        "as_of_date": as_of, "bse_active_list_url": BSE_LIST_URL,
        "bse_active_list_sha256": active_hash, "bse_metadata_url": BSE_META_URL,
        "classification_source": "BSE official ComHeadernew API; exact SecurityCode and ISIN verified",
    }, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
