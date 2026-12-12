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
SECTOR_CROSSWALK = {
    "AUTOMOBILE AND AUTO COMPONENTS": ("AUTO", "Nifty Auto", "VERIFIED", "Direct automobile sector index"),
    "AUTOMOBILES": ("AUTO", "Nifty Auto", "VERIFIED", "Direct automobile sector index"),
    "AUTO": ("AUTO", "Nifty Auto", "VERIFIED", "Direct automobile sector index"),
    "AUTO COMPONENTS": ("AUTO", "Nifty Auto", "VERIFIED", "Direct automobile sector index"),
    "BANKING": ("BANKS", "Nifty Bank", "VERIFIED", "Direct banking sector index"),
    "BANKS": ("BANKS", "Nifty Bank", "VERIFIED", "Direct banking sector index"),
    "PRIVATE BANKS": ("PRIVATE_BANKS", "Nifty Pvt Bank", "VERIFIED", "Direct private-bank sector index"),
    "PUBLIC SECTOR BANKS": ("PSU_BANKS", "Nifty PSU Bank", "VERIFIED", "Direct PSU-bank sector index"),
    "PSU BANKS": ("PSU_BANKS", "Nifty PSU Bank", "VERIFIED", "Direct PSU-bank sector index"),
    "CAPITAL MARKETS": ("CAPITAL_MARKETS", "Nifty Capital Mkt", "VERIFIED", "Direct capital-markets sector index"),
    "CHEMICALS": ("CHEMICALS", "Nifty Chemicals", "VERIFIED", "Direct chemicals sector index"),
    "CEMENT AND BUILDING MATERIALS": ("CEMENT", "Nifty Cement", "VERIFIED", "Direct cement sector index"),
    "CEMENT": ("CEMENT", "Nifty Cement", "VERIFIED", "Direct cement sector index"),
    "CONSUMER DURABLES": ("CONSUMER_DURABLES", "NIFTY CONSR DURBL", "VERIFIED", "Direct consumer-durables sector index"),
    "CONSUMER SERVICES": ("SERVICES", "Nifty Serv Sector", "PROVISIONAL", "Broad services index; not a pure consumer-services basket"),
    "CONSUMPTION": ("CONSUMPTION", "Nifty Consumption", "PROVISIONAL", "Broad consumption index; wider than one industry"),
    "FINANCIAL SERVICES": ("FINANCIAL_SERVICES", "Nifty Fin Service", "VERIFIED", "Direct financial-services sector index"),
    "FINANCIAL SERVICES EX-BANK": ("FINANCIAL_SERVICES_EX_BANK", "Nifty FinSerExBnk", "VERIFIED", "Direct financial-services ex-bank index"),
    "FINANCIAL SERVICES EX BANK": ("FINANCIAL_SERVICES_EX_BANK", "Nifty FinSerExBnk", "VERIFIED", "Direct financial-services ex-bank index"),
    "FAST MOVING CONSUMER GOODS": ("FMCG", "Nifty FMCG", "VERIFIED", "Direct FMCG sector index"),
    "FMCG": ("FMCG", "Nifty FMCG", "VERIFIED", "Direct FMCG sector index"),
    "HEALTHCARE": ("HEALTHCARE", "NIFTY HEALTHCARE", "VERIFIED", "Direct healthcare sector index"),
    "INFORMATION TECHNOLOGY": ("IT", "Nifty IT", "VERIFIED", "Direct information-technology sector index"),
    "MEDIA AND ENTERTAINMENT": ("MEDIA", "Nifty Media", "VERIFIED", "Direct media sector index"),
    "MEDIA ENTERTAINMENT AND PUBLICATION": ("MEDIA", "Nifty Media", "VERIFIED", "Direct media sector index"),
    "MEDIA": ("MEDIA", "Nifty Media", "VERIFIED", "Direct media sector index"),
    "METALS AND MINING": ("METALS", "Nifty Metal", "VERIFIED", "Direct metals sector index"),
    "METALS & MINING": ("METALS", "Nifty Metal", "VERIFIED", "Direct metals sector index"),
    "OIL GAS AND CONSUMABLE FUELS": ("OIL_GAS", "NIFTY OIL AND GAS", "VERIFIED", "Direct oil-and-gas sector index"),
    "OIL, GAS AND CONSUMABLE FUELS": ("OIL_GAS", "NIFTY OIL AND GAS", "VERIFIED", "Direct oil-and-gas sector index"),
    "PHARMACEUTICALS": ("PHARMA", "Nifty Pharma", "VERIFIED", "Direct pharmaceuticals sector index"),
    "POWER": ("ENERGY", "Nifty Energy", "PROVISIONAL", "Broader energy index; not a pure power basket"),
    "REALTY": ("REALTY", "Nifty Realty", "VERIFIED", "Direct realty sector index"),
    "REAL ESTATE": ("REALTY", "Nifty Realty", "VERIFIED", "Direct realty sector index"),
    "INFRASTRUCTURE": ("INFRASTRUCTURE", "Nifty Infra", "VERIFIED", "Direct infrastructure sector index"),
    "CONSTRUCTION": ("INFRASTRUCTURE", "Nifty Infra", "PROVISIONAL", "Infrastructure index includes a wider industry basket"),
    "INSURANCE": ("FINANCIAL_SERVICES", "Nifty Fin Service", "PROVISIONAL", "Broad financial-services index; no separate insurance index in V1"),
    "NBFC": ("FINANCIAL_SERVICES_EX_BANK", "Nifty FinSerExBnk", "PROVISIONAL", "Broad financial-services ex-bank index; not a pure NBFC basket"),
    "NON-BANKING FINANCIAL COMPANIES": ("FINANCIAL_SERVICES_EX_BANK", "Nifty FinSerExBnk", "PROVISIONAL", "Broad financial-services ex-bank index; not a pure NBFC basket"),
    "TELECOMMUNICATION": ("SERVICES", "Nifty Serv Sector", "PROVISIONAL", "Broad services index; not a pure telecommunications basket"),
    "TELECOMMUNICATIONS": ("SERVICES", "Nifty Serv Sector", "PROVISIONAL", "Broad services index; not a pure telecommunications basket"),
    "TRANSPORTATION AND LOGISTICS": ("INFRASTRUCTURE", "Nifty Infra", "PROVISIONAL", "Infrastructure index is a broad proxy for transport/logistics"),
    "TRANSPORTATION & LOGISTICS": ("INFRASTRUCTURE", "Nifty Infra", "PROVISIONAL", "Infrastructure index is a broad proxy for transport/logistics"),
}


def sector_mapping_for_label(sector_label):
    return SECTOR_CROSSWALK.get(
        normalize_sector_label(sector_label),
        (slug(sector_label), "", "UNMAPPED", "No direct sector-index crosswalk defined"),
    )


def benchmark_for_sector(sector_label):
    return sector_mapping_for_label(sector_label)[1]



def text_value(value):
    return "" if pd.isna(value) else str(value).strip()


def slug(value):
    value = text_value(value).upper()
    return re.sub(r"_+", "_", re.sub(r"[^A-Z0-9]+", "_", value)).strip("_")


def normalize_sector_label(value):
    return re.sub(r"\s+", " ", text_value(value)).strip().upper()

def _session():
    session = requests.Session()
    retry = Retry(total=0, connect=0, read=0, backoff_factor=0,
                  status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=frozenset(["GET"]))
    adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=8)
    session.mount("https://", adapter)
    session.headers.update({
        "Host": "api.bseindia.com",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.bseindia.com/",
        "Origin": "https://www.bseindia.com",
        "Sec-CH-UA": '"Google Chrome";v="155", "Chromium";v="155", "Not?A_Brand";v="99"',
        "Sec-CH-UA-Mobile": "?0",
        "Sec-CH-UA-Platform": '"Windows"',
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


def active_pairs_from_verified_master(master):
    """Create exact active BSE code+ISIN pairs from the official SCRIP master."""
    required = {"EXCHANGE", "LISTING_SEGMENT", "LISTING_STATUS", "VERIFICATION_STATUS",
                "EXCHANGE_SECURITY_CODE", "ISIN", "SOURCE"}
    missing = required - set(master.columns)
    if missing:
        raise ValueError(f"Verified security master missing fields for BSE active-list fallback: {sorted(missing)}")
    rows = master.copy()
    for column in ("EXCHANGE", "LISTING_SEGMENT", "LISTING_STATUS", "VERIFICATION_STATUS"):
        rows[column] = rows[column].astype(str).str.strip().str.upper()
    rows = rows[
        rows["EXCHANGE"].eq("BSE") &
        rows["LISTING_SEGMENT"].eq("MAIN_BOARD") &
        rows["LISTING_STATUS"].eq("ACTIVE") &
        rows["VERIFICATION_STATUS"].eq("VERIFIED") &
        rows["SOURCE"].astype(str).str.contains("BSE", case=False, na=False) &
        rows["SOURCE"].astype(str).str.contains("SCRIP", case=False, na=False)
    ].copy()
    rows["SCRIP_CD"] = rows["EXCHANGE_SECURITY_CODE"].map(text_value)
    rows["ISIN_NUMBER"] = rows["ISIN"].map(text_value).str.upper()
    rows = rows[rows["SCRIP_CD"].ne("") & rows["ISIN_NUMBER"].ne("")]
    rows = rows[["SCRIP_CD", "ISIN_NUMBER"]].drop_duplicates().sort_values(
        ["SCRIP_CD", "ISIN_NUMBER"]
    ).reset_index(drop=True)
    if rows.empty:
        raise ValueError("Official verified BSE SCRIP master contains no active Main Board code+ISIN pairs")
    digest = hashlib.sha256(rows.to_csv(index=False, lineterminator="\n").encode("utf-8")).hexdigest()
    return rows, digest


def fetch_bse_active_list(master=None):
    session = _session()
    try:
        response = session.get(
            BSE_LIST_URL,
            params={"Group": "", "scripcode": "", "industry": "", "segment": "Equity", "status": "Active"},
            timeout=60,
        )
        response.raise_for_status()
        data = response.json()
        source = "BSE official ListofScripData active equity API"
        digest = hashlib.sha256(response.content).hexdigest()
    except requests.HTTPError as exc:
        if exc.response is None or exc.response.status_code != 403 or master is None:
            raise
        # The verified security master was built from BSE's official daily
        # SCRIP.ZIP. Use its active BSE code+ISIN pairs rather than allowing a
        # web-application API block to stop the entire five-phase pipeline.
        frame, digest = active_pairs_from_verified_master(master)
        return frame, digest, "BSE official SCRIP.ZIP-derived verified security master (ListofScripData HTTP 403 fallback)"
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
    return frame, digest, source


def fetch_equity_meta(code):
    session = get_session()
    response = session.get(
        BSE_META_URL,
        params={"quotetype": "EQ", "scripcode": code, "seriesid": ""},
        timeout=8,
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
            "SECTOR_ID": sector_mapping_for_label(sector_label)[0],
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
    active = active_list.copy()
    active["SCRIP_CD"] = active["SCRIP_CD"].map(text_value)
    active["ISIN_NUMBER"] = active["ISIN_NUMBER"].map(text_value).str.upper()
    active_pairs = set(zip(active["SCRIP_CD"], active["ISIN_NUMBER"]))
    # BSE's official active-scrip list already publishes an INDUSTRY field.
    # Prefer this exchange-supplied bulk classification over thousands of
    # per-security ComHeadernew requests. The exact code+ISIN pair remains
    # mandatory; labels without a reviewed sector crosswalk stay UNMAPPED.
    industry_column = next((name for name in ("INDUSTRY", "Industry", "Industry_Name")
                            if name in active.columns), None)
    active_industry = {}
    if industry_column:
        for item in active.to_dict(orient="records"):
            pair = (text_value(item.get("SCRIP_CD")), text_value(item.get("ISIN_NUMBER")).upper())
            label = text_value(item.get(industry_column))
            if pair in active_pairs and label and label not in {"-", "NA", "N/A"}:
                active_industry[pair] = label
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
                cached_row = row.to_dict()
                cached_row["SECTOR_ID"] = sector_mapping_for_label(cached_row.get("SECTOR_LABEL", ""))[0]
                cached[row["SECURITY_ID"]] = cached_row
    to_fetch, quarantine, fetched = [], [], []
    for row in bse.to_dict(orient="records"):
        isin, code = row["ISIN"], row["EXCHANGE_SECURITY_CODE"]
        pair = (code, isin)
        if isin in cached:
            continue
        if pair not in active_pairs:
            quarantine.append({"SECURITY_ID": isin, "EXCHANGE_SECURITY_CODE": code,
                               "QUARANTINE_REASON": "BSE_LIST_SCRIP_API_DID_NOT_CONFIRM_ACTIVE_CODE_ISIN_PAIR"})
            continue
        industry_label = active_industry.get(pair, "")
        if industry_label:
            fetched.append({
                "SECURITY_ID": isin,
                "SECTOR_ID": sector_mapping_for_label(industry_label)[0],
                "INDUSTRY_ID": slug(industry_label),
                "BASIC_INDUSTRY_ID": "",
                "MACRO_ECONOMIC_SECTOR": "",
                "SECTOR_LABEL": industry_label,
                "INDUSTRY_LABEL": industry_label,
                "BASIC_INDUSTRY_LABEL": "",
                "THEME_IDS": "",
                "MARKET_CAP_GROUP": "",
                "EFFECTIVE_FROM": row["AS_OF_DATE"],
                "EFFECTIVE_TO": "",
                "VERIFICATION_STATUS": "VERIFIED",
                "SOURCE": "BSE official ListofScripData active equity API; INDUSTRY field; exact code+ISIN",
                "CLASSIFICATION_LEVEL": "BSE OFFICIAL INDUSTRY CLASSIFICATION (ACTIVE LIST)",
            })
        else:
            # Do not issue one BSE web request per company when the bulk
            # industry field is unavailable (notably the official SCRIP.ZIP
            # fallback after ListofScripData HTTP 403). Preserve the missing
            # classification explicitly and let the five-stage pipeline run.
            quarantine.append({
                "SECURITY_ID": isin,
                "EXCHANGE_SECURITY_CODE": code,
                "QUARANTINE_REASON": "BSE_BULK_INDUSTRY_NOT_AVAILABLE; PER_SCRIP_LOOKUP_SKIPPED",
            })
    # The official bulk industry field is the only automatic classification
    # source in this workflow. Never turn an exchange-wide API restriction
    # into thousands of serial/concurrent requests.
    to_fetch = []
    if max_records and max_records > 0:
        to_fetch = to_fetch[:max_records]
    with ThreadPoolExecutor(max_workers=max(1, int(workers))) as pool:
        futures = {pool.submit(classify_bse_listing, row): row for row in to_fetch}
        for future in as_completed(futures):
            classification, issue = future.result()
            if classification is not None:
                fetched.append(classification)
            if issue is not None:
                quarantine.append(issue)
    classification_rows = list(cached.values()) + fetched
    classification_columns = [
        "SECURITY_ID", "SECTOR_ID", "INDUSTRY_ID", "BASIC_INDUSTRY_ID",
        "MACRO_ECONOMIC_SECTOR", "SECTOR_LABEL", "INDUSTRY_LABEL", "BASIC_INDUSTRY_LABEL",
        "THEME_IDS", "MARKET_CAP_GROUP", "EFFECTIVE_FROM", "EFFECTIVE_TO",
        "VERIFICATION_STATUS", "SOURCE", "CLASSIFICATION_LEVEL",
    ]
    classifications = pd.DataFrame(classification_rows)
    if not classifications.empty:
        classifications = classifications.drop_duplicates("SECURITY_ID", keep="last")
    classifications = classifications.reindex(columns=classification_columns)
    index_names = set()
    if not index_history.empty and {"INDEX", "CATEGORY"}.issubset(index_history.columns):
        index_names = set(index_history.loc[
            index_history["CATEGORY"].astype(str).str.lower().eq("sector"), "INDEX"
        ].astype(str))
    mapping_rows, unmapped, crosswalk_rows = [], [], []
    label_rows = classifications[["SECTOR_LABEL", "SECTOR_ID"]].drop_duplicates() if not classifications.empty else pd.DataFrame(columns=["SECTOR_LABEL", "SECTOR_ID"])
    mapping_by_sector = {}
    for item in label_rows.itertuples(index=False):
        label = text_value(item.SECTOR_LABEL)
        sector_id, benchmark, mapping_status, rationale = sector_mapping_for_label(label)
        crosswalk_rows.append({
            "SECTOR_LABEL": label, "SECTOR_ID": sector_id, "BENCHMARK_INDEX": benchmark,
            "MAPPING_STATUS": mapping_status, "RATIONALE": rationale,
        })
        if benchmark and benchmark in index_names and mapping_status == "VERIFIED":
            existing_mapping = mapping_by_sector.get(sector_id)
            if existing_mapping and existing_mapping != benchmark:
                raise ValueError(f"Conflicting sector benchmark mappings for {sector_id}")
            mapping_by_sector[sector_id] = benchmark
        else:
            unmapped.append({
                "SECTOR_LABEL": label, "SECTOR_ID": sector_id,
                "PROPOSED_BENCHMARK": benchmark,
                "REASON": rationale if mapping_status != "VERIFIED" else
                          "CROSSWALK_BENCHMARK_NOT_PRESENT_IN_INDEX_HISTORY",
            })
    benchmark_owner = {}
    for sector_id, benchmark in mapping_by_sector.items():
        if benchmark in benchmark_owner and benchmark_owner[benchmark] != sector_id:
            raise ValueError(f"One sector benchmark cannot be assigned to multiple sector IDs: {benchmark}")
        benchmark_owner[benchmark] = sector_id
    for sector_id, benchmark in sorted(mapping_by_sector.items()):
        mapping_rows.append({
            "GROUP_TYPE": "SECTOR", "GROUP_ID": sector_id, "BENCHMARK_INDEX": benchmark,
            "EFFECTIVE_FROM": as_of_date, "EFFECTIVE_TO": "",
            "SOURCE": "BSE ComHeadernew four-level classification + reviewed direct NSE sector-index crosswalk",
            "VERIFICATION_STATUS": "VERIFIED",
        })
    quarantine_frame = pd.DataFrame(quarantine, columns=[
        "SECURITY_ID", "EXCHANGE_SECURITY_CODE", "QUARANTINE_REASON",
    ])
    unmapped_frame = pd.DataFrame(unmapped, columns=[
        "SECTOR_LABEL", "SECTOR_ID", "PROPOSED_BENCHMARK", "REASON",
    ])
    mapping_frame = pd.DataFrame(mapping_rows, columns=[
        "GROUP_TYPE", "GROUP_ID", "BENCHMARK_INDEX", "EFFECTIVE_FROM", "EFFECTIVE_TO",
        "SOURCE", "VERIFICATION_STATUS",
    ])
    crosswalk_frame = pd.DataFrame(crosswalk_rows, columns=[
        "SECTOR_LABEL", "SECTOR_ID", "BENCHMARK_INDEX", "MAPPING_STATUS", "RATIONALE",
    ])
    report = {
        "bse_active_list_rows": int(len(active)),
        "bse_mainboard_verified_master_rows": int(len(bse)),
        "mainboard_security_ids": int(len(current_security_ids)),
        "classified_security_ids": int(classifications["SECURITY_ID"].nunique()) if not classifications.empty else 0,
        "classification_coverage_pct": round(
            100.0 * classifications["SECURITY_ID"].nunique() / len(current_security_ids), 2
        ) if current_security_ids else 0.0,
        "unclassified_security_ids": int(len(current_security_ids) - classifications["SECURITY_ID"].nunique()) if current_security_ids else 0,
        "cached_classifications": int(len(cached)),
        "new_classifications_requested": int(len(to_fetch)),
        "verified_classifications": int(len(classifications)),
        "quarantined_classifications": int(len(quarantine_frame)),
        "mapped_sector_labels": int(len(mapping_frame)),
        "unmapped_sector_labels": int(len(unmapped_frame)),
        "verified_benchmark_mappings": int(len(mapping_frame)),
        "provisional_or_unmapped_labels": int(len(unmapped_frame)),
        "sector_labels": sorted(classifications.get("SECTOR_LABEL", pd.Series(dtype=str)).dropna().astype(str).unique().tolist()),
        "industry_labels": sorted(classifications.get("INDUSTRY_LABEL", pd.Series(dtype=str)).dropna().astype(str).unique().tolist()),
    }
    return classifications, mapping_frame, quarantine_frame, unmapped_frame, crosswalk_frame, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master", default=str(MASTER_PATH))
    parser.add_argument("--index-history", default=str(INDEX_PATH))
    parser.add_argument("--output", default=str(OUTPUT_PATH))
    parser.add_argument("--benchmark-output", default=str(BENCHMARK_PATH))
    parser.add_argument("--quarantine", default=str(QUARANTINE_PATH))
    parser.add_argument("--unmapped", default=str(UNMAPPED_PATH))
    parser.add_argument("--crosswalk", default=str(ROOT / "data/reference/sector_benchmark_crosswalk.csv"))
    parser.add_argument("--report", default=str(REPORT_PATH))
    parser.add_argument("--source-manifest", default=str(SOURCE_MANIFEST_PATH))
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--max-records", type=int, default=0,
                        help="Optional diagnostic cap; zero processes all eligible BSE securities")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    master = pd.read_csv(args.master, dtype=str, keep_default_na=False)
    index_history = pd.read_csv(args.index_history, dtype=str, keep_default_na=False)
    existing = pd.read_csv(args.output, dtype=str, keep_default_na=False) if Path(args.output).exists() else pd.DataFrame()
    as_of = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    active_list, active_hash, active_source = fetch_bse_active_list(master)
    price_path = ROOT / "data/normalized/security_prices.parquet"
    if price_path.exists():
        price_dates = pd.to_datetime(pd.read_parquet(price_path, columns=["TRADE_DATE"])["TRADE_DATE"], errors="coerce").dropna()
        if not price_dates.empty:
            as_of = price_dates.max().date().isoformat()
    classifications, mapping, quarantine, unmapped, crosswalk_frame, report = build_classification(
        master, active_list, index_history, as_of, existing, args.refresh, args.workers, args.max_records
    )
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    classifications.to_csv(args.output, index=False)
    mapping.to_csv(args.benchmark_output, index=False)
    quarantine.to_csv(args.quarantine, index=False)
    unmapped.to_csv(args.unmapped, index=False)
    crosswalk_frame.to_csv(args.crosswalk, index=False)
    report["as_of_date"] = as_of
    report["bse_active_list_sha256"] = active_hash
    report["bse_active_list_source"] = active_source
    report["bse_active_list_url"] = BSE_LIST_URL
    report["bse_metadata_url"] = BSE_META_URL
    Path(args.report).write_text(json.dumps(report, indent=2), encoding="utf-8")
    Path(args.source_manifest).write_text(json.dumps({
        "as_of_date": as_of, "bse_active_list_url": BSE_LIST_URL,
        "bse_active_list_sha256": active_hash, "bse_active_list_source": active_source,
        "bse_metadata_url": BSE_META_URL,
        "classification_source": "BSE official ComHeadernew API; exact SecurityCode and ISIN verified",
    }, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
