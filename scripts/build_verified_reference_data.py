#!/usr/bin/env python3
"""Build the effective-dated NSE/BSE Main Board reference master and session calendar.

NSE identity is anchored to the official EQUITY_L register and its matching
CM-MII instrument master. BSE identity is anchored to the official Scrip Master.
Duplicate BSE ISIN/code aliases are resolved only by exact code+ISIN observations
in the downloaded BSE EOD history. Ambiguous rows remain pending/quarantined.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

try:
    from scripts.reconcile_bse_nse_security_masters import (
        parse_bse_zip, parse_nse_gzip, normalize as normalize_exchange_master,
    )
except ImportError:
    from reconcile_bse_nse_security_masters import (
        parse_bse_zip, parse_nse_gzip, normalize as normalize_exchange_master,
    )

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW_PRICES = DATA / "processed" / "eod_prices.parquet"
PRICE_MANIFEST = DATA / "processed" / "eod_prices.manifest.json"
OUTPUT_DIR = DATA / "reference"
BSE_URL = "https://www.bseindia.com/downloads/Help/file/scrip.zip"
NSE_EQUITY_URLS = (
    "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv",
    "https://archives.nseindia.com/content/equities/EQUITY_L.csv",
)
NSE_MII_URL = "https://nsearchives.nseindia.com/content/cm/NSE_CM_security_{date}.csv.gz"
NSE_MAINBOARD_SERIES = {"EQ", "BE", "BZ"}
BSE_SME_SERIES = {"M", "MT", "MS", "TS"}
ISIN_RE = re.compile(r"^INE[A-Z0-9]{9}$")
MASTER_COLUMNS = [
    "SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE", "LISTING_SEGMENT",
    "EXCHANGE_SECURITY_CODE", "SYMBOL", "SERIES", "COMPANY_NAME",
    "EFFECTIVE_FROM", "EFFECTIVE_TO", "LISTING_STATUS", "VERIFICATION_STATUS",
    "SOURCE", "EFFECTIVE_DATE_BASIS",
]
CALENDAR_COLUMNS = ["EXCHANGE", "SESSION_DATE", "SESSION_STATUS", "SOURCE", "VERIFICATION_STATUS"]
QUARANTINE_COLUMNS = [
    "EXCHANGE", "ISIN", "EXCHANGE_SECURITY_CODE", "SYMBOL", "COMPANY_NAME",
    "SOURCE", "QUARANTINE_REASON",
]


def _text(value):
    return "" if pd.isna(value) else str(value).strip()


def _date(value):
    text = _text(value)
    if not text:
        return pd.NaT
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%B-%Y", "%d/%m/%Y", "%d-%m-%Y"):
        parsed = pd.to_datetime(text, format=fmt, errors="coerce")
        if pd.notna(parsed):
            return parsed.normalize()
    return pd.to_datetime(text, errors="coerce", dayfirst=True).normalize()


def _sha(payload):
    return hashlib.sha256(payload).hexdigest()


def _headers(referer):
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
        "Accept": "*/*",
        "Referer": referer,
    }


def _column(frame, aliases, required=True):
    normalized = {
        re.sub(r"[^A-Z0-9]+", "_", str(c).strip().upper()).strip("_"): c
        for c in frame.columns
    }
    for alias in aliases:
        key = re.sub(r"[^A-Z0-9]+", "_", alias.strip().upper()).strip("_")
        if key in normalized:
            return normalized[key]
    if required:
        raise ValueError(f"Missing expected source column {aliases}; received {list(frame.columns)}")
    return None


def parse_nse_equity_list(payload):
    raw = pd.read_csv(io.BytesIO(payload), dtype=str, keep_default_na=False)
    cols = {
        "SYMBOL": _column(raw, ["SYMBOL"]),
        "COMPANY_NAME": _column(raw, ["NAME OF COMPANY", "COMPANY NAME", "NAME"]),
        "SERIES": _column(raw, ["SERIES"]),
        "LISTING_DATE": _column(raw, ["DATE OF LISTING", "LISTING DATE"]),
        "ISIN": _column(raw, ["ISIN NUMBER", "ISIN"]),
    }
    out = pd.DataFrame({k: raw[v].astype(str).str.strip() for k, v in cols.items()})
    out["SYMBOL"] = out["SYMBOL"].str.upper()
    out["SERIES"] = out["SERIES"].str.upper()
    out["ISIN"] = out["ISIN"].str.upper()
    out["LISTING_DATE"] = out["LISTING_DATE"].map(_date)
    out = out[out["SERIES"].isin(NSE_MAINBOARD_SERIES) & out["ISIN"].str.match(ISIN_RE, na=False)]
    out = out[out["SYMBOL"].ne("") & out["COMPANY_NAME"].ne("") & out["LISTING_DATE"].notna()]
    out = out.drop_duplicates(["ISIN", "SYMBOL", "SERIES"]).reset_index(drop=True)
    if out.empty:
        raise ValueError("NSE EQUITY_L.csv yielded no valid Main Board EQ/BE/BZ rows")
    if out["ISIN"].duplicated(keep=False).any():
        ambiguous = out[out["ISIN"].duplicated(keep=False)][["ISIN", "SYMBOL", "SERIES"]]
        raise ValueError("NSE EQUITY_L.csv has ambiguous duplicate ISIN identities: " + ambiguous.head(10).to_json(orient="records"))
    return out


def _raw_observations(raw_prices):
    if raw_prices is None or raw_prices.empty:
        return pd.DataFrame(columns=["exchange", "instrument_code", "isin", "trade_date", "symbol", "series"])
    required = {"exchange", "trade_date"}
    if required - set(raw_prices.columns):
        raise ValueError(f"Raw EOD Parquet lacks {sorted(required - set(raw_prices.columns))}")
    raw = raw_prices.copy()
    for col in ("instrument_code", "isin", "symbol", "series"):
        if col not in raw:
            raw[col] = ""
        raw[col] = raw[col].map(_text)
    raw["exchange"] = raw["exchange"].map(_text).str.upper()
    raw["instrument_code"] = raw["instrument_code"].str.strip()
    raw["isin"] = raw["isin"].str.strip().str.upper()
    raw["trade_date"] = pd.to_datetime(raw["trade_date"], errors="coerce").dt.normalize()
    return raw.dropna(subset=["trade_date"])


def _observed_codes(raw, exchange, isin, candidates):
    if raw.empty:
        return {}
    part = raw[(raw["exchange"] == exchange) & raw["instrument_code"].isin(candidates)]
    if part["isin"].ne("").any():
        part = part[part["isin"].eq(isin)]
    if part.empty:
        return {}
    return {
        code: {
            "min_date": group["trade_date"].min(),
            "max_date": group["trade_date"].max(),
            "dates": sorted(group["trade_date"].dropna().unique()),
        }
        for code, group in part.groupby("instrument_code")
    }


def build_nse_listings(equity, mii, raw, source, mii_source_date):
    m = normalize_exchange_master(mii).copy()
    for col in ("CODE", "SYMBOL", "SERIES", "NAME", "ISIN", "SECURITY_TYPE"):
        if col not in m:
            m[col] = ""
        m[col] = m[col].map(_text)
    for col in ("CODE", "SYMBOL", "SERIES", "ISIN", "SECURITY_TYPE"):
        m[col] = m[col].str.upper() if col != "CODE" else m[col]
    if "SECURITY_TYPE" in m:
        m = m[m["SECURITY_TYPE"].isin({"0", "EQ"})]
    rows, quarantine = [], []
    for r in equity.itertuples(index=False):
        isin, symbol, series = r.ISIN, r.SYMBOL, r.SERIES
        candidates = m[(m["ISIN"] == isin) & (m["SYMBOL"] == symbol) & (m["SERIES"] == series)]
        # Exact ISIN+series fallback is allowed only when it still resolves to
        # the official current symbol. No fuzzy/company-name matching.
        if candidates.empty:
            candidates = m[(m["ISIN"] == isin) & (m["SERIES"] == series) & (m["SYMBOL"] == symbol)]
        codes = sorted(set(candidates["CODE"].astype(str).str.strip()) - {""})
        if len(codes) > 1:
            observed = _observed_codes(raw, "NSE", isin, set(codes))
            codes = sorted(observed)
            if not codes:
                quarantine.append({
                    "EXCHANGE": "NSE", "ISIN": isin, "EXCHANGE_SECURITY_CODE": "|".join(sorted(set(candidates["CODE"]))),
                    "SYMBOL": symbol, "COMPANY_NAME": r.COMPANY_NAME, "SOURCE": source,
                    "QUARANTINE_REASON": "AMBIGUOUS_NSE_INSTRUMENT_CODES_NOT_OBSERVED_IN_EOD",
                })
                continue
        if not codes:
            quarantine.append({
                "EXCHANGE": "NSE", "ISIN": isin, "EXCHANGE_SECURITY_CODE": "",
                "SYMBOL": symbol, "COMPANY_NAME": r.COMPANY_NAME, "SOURCE": source,
                "QUARANTINE_REASON": "NO_EXACT_NSE_MII_CODE_FOR_OFFICIAL_EQUITY_LIST_ROW",
            })
            continue
        for code in codes:
            listing_id = f"NSE:{code}:{isin}"
            rows.append({
                "SECURITY_ID": isin, "LISTING_ID": listing_id, "ISIN": isin,
                "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD",
                "EXCHANGE_SECURITY_CODE": code, "SYMBOL": symbol, "SERIES": series,
                "COMPANY_NAME": r.COMPANY_NAME,
                "EFFECTIVE_FROM": r.LISTING_DATE.date().isoformat(), "EFFECTIVE_TO": "",
                "LISTING_STATUS": "ACTIVE", "VERIFICATION_STATUS": "VERIFIED",
                "SOURCE": f"{source}; NSE_CM_security_{mii_source_date}.csv.gz",
                "EFFECTIVE_DATE_BASIS": "OFFICIAL_NSE_EQUITY_LISTING_DATE",
            })
    return rows, quarantine


def build_bse_listings(bse_frame, raw, source, source_date):
    b = normalize_exchange_master(bse_frame).copy()
    required = {"CODE", "SYMBOL", "NAME", "ISIN", "SERIES", "SECURITY_TYPE", "BSE_MASTER_STATUS"}
    missing = required - set(b.columns)
    if missing:
        raise ValueError(f"BSE Scrip Master missing required normalized fields: {sorted(missing)}")
    for col in ("CODE", "SYMBOL", "NAME", "ISIN", "SERIES", "SECURITY_TYPE", "BSE_MASTER_STATUS"):
        b[col] = b[col].map(_text)
    for col in ("ISIN", "SERIES", "SECURITY_TYPE", "BSE_MASTER_STATUS"):
        b[col] = b[col].str.upper()
    b["VALID_CODE"] = b["CODE"].str.fullmatch(r"\d+").fillna(False)
    b["VALID_ISIN"] = b["ISIN"].str.match(ISIN_RE, na=False)
    b["IS_ACTIVE"] = b["BSE_MASTER_STATUS"].eq("A")
    b["IS_EQ"] = b["SECURITY_TYPE"].eq("EQ")
    b["IS_SME"] = b["SERIES"].isin(BSE_SME_SERIES)
    eligible = b[b["VALID_CODE"] & b["VALID_ISIN"] & b["IS_ACTIVE"] & b["IS_EQ"] & ~b["IS_SME"]].copy()
    rows, quarantine = [], []
    # Index BSE EOD evidence once. Re-scanning the complete multi-year raw
    # price file once per ISIN made this reference build scale as
    # securities × EOD rows and stalled the workflow.
    bse_observations = {}
    if raw is not None and not raw.empty:
        evidence = raw[
            raw["exchange"].eq("BSE") & raw["isin"].ne("") &
            raw["instrument_code"].ne("") & raw["trade_date"].notna()
        ]
        grouped = evidence.groupby(["isin", "instrument_code"], sort=False)["trade_date"].agg(["min", "max"])
        for (isin_key, code_key), dates in grouped.iterrows():
            bse_observations.setdefault(str(isin_key), {})[str(code_key)] = {
                "min_date": dates["min"], "max_date": dates["max"]
            }
    for isin, group in eligible.groupby("ISIN", sort=True):
        codes = sorted(set(group["CODE"]))
        observations = {code: bse_observations.get(str(isin), {})[code]
                        for code in codes if code in bse_observations.get(str(isin), {})}
        selected = []
        if len(codes) == 1:
            code = codes[0]
            evidence = observations.get(code)
            if evidence:
                selected = [(code, evidence["min_date"], None,
                             "UNIQUE_ACTIVE_CODE_CONFIRMED_BY_EXACT_BSE_EOD")]
            else:
                selected = [(code, None, None, "UNIQUE_ACTIVE_BSE_SCRIP_MASTER_CODE_NO_HISTORICAL_EOD_EVIDENCE")]
        elif len(observations) == 1:
            code = next(iter(observations))
            selected = [(code, observations[code]["min_date"], None, "UNIQUE_CODE_CONFIRMED_BY_BSE_EOD")]
        elif len(observations) > 1:
            ordered = sorted(observations.items(), key=lambda item: item[1]["min_date"])
            disjoint = all(ordered[i][1]["max_date"] < ordered[i + 1][1]["min_date"]
                           for i in range(len(ordered) - 1))
            if disjoint:
                for i, (code, evidence) in enumerate(ordered):
                    # Inclusive EFFECTIVE_TO must end on the last observed date
                    # for this code, not the next code's first date.
                    end = evidence["max_date"]
                    selected.append((code, evidence["min_date"], end, "NON_OVERLAPPING_CODE_HISTORY"))
        if not selected:
            quarantine.append({
                "EXCHANGE": "BSE", "ISIN": isin, "EXCHANGE_SECURITY_CODE": "|".join(codes),
                "SYMBOL": "|".join(sorted(set(group["SYMBOL"]))),
                "COMPANY_NAME": "|".join(sorted(set(group["NAME"]))), "SOURCE": source,
                "QUARANTINE_REASON": "AMBIGUOUS_BSE_SCRIP_CODES_NOT_RESOLVED_BY_EXACT_EOD_OBSERVATIONS",
            })
            continue
        for code, observed_start, observed_end, evidence_status in selected:
            match = group[group["CODE"].eq(code)].iloc[0]
            if observed_start is not None:
                effective_from = pd.Timestamp(observed_start).normalize()
                basis = "FIRST_EXACT_BSE_EOD_OBSERVATION"
            else:
                effective_from = pd.Timestamp(source_date).normalize()
                basis = "BSE_MASTER_SNAPSHOT_DATE_NO_EARLIER_PRICE_OBSERVATION"
            effective_to = "" if observed_end is None else pd.Timestamp(observed_end).normalize().date().isoformat()
            rows.append({
                "SECURITY_ID": isin, "LISTING_ID": f"BSE:{code}:{isin}", "ISIN": isin,
                "EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD",
                "EXCHANGE_SECURITY_CODE": code, "SYMBOL": match["SYMBOL"],
                "SERIES": match["SERIES"], "COMPANY_NAME": match["NAME"],
                "EFFECTIVE_FROM": effective_from.date().isoformat(),
                "EFFECTIVE_TO": effective_to, "LISTING_STATUS": "ACTIVE",
                "VERIFICATION_STATUS": "VERIFIED",
                "SOURCE": f"{source}; evidence={evidence_status}",
                "EFFECTIVE_DATE_BASIS": basis,
            })
    return rows, quarantine


def build_calendar(manifest):
    rows = []
    official = manifest.get("official_calendar", [])
    official_lookup = {}
    for item in official:
        exchange = _text(item.get("EXCHANGE")).upper()
        session_date = pd.to_datetime(item.get("SESSION_DATE"), errors="coerce")
        if exchange in {"NSE", "BSE"} and pd.notna(session_date):
            official_lookup[(exchange, session_date.date())] = item
    actual_sources = set()
    for source in manifest.get("sources", []):
        exchange = _text(source.get("exchange")).upper()
        if exchange not in {"NSE", "BSE"}:
            continue
        if int(source.get("valid_rows", 0) or 0) <= 0:
            continue
        if _text(source.get("source_status")) == "DUPLICATE_ARCHIVE_POINTER":
            continue
        date_text = _text(source.get("trade_date_file"))
        parsed = pd.to_datetime(date_text, format="%Y%m%d", errors="coerce")
        if pd.isna(parsed):
            continue
        source_file = _text(source.get("source_file"))
        digest = _text(source.get("sha256"))
        if not source_file or not digest:
            continue
        key = (exchange, parsed.date())
        official_row = official_lookup.get(key, {})
        status = "SPECIAL_OPEN" if _text(official_row.get("SESSION_STATUS")).upper() == "SPECIAL_OPEN" else "OPEN"
        rows.append({
            "EXCHANGE": exchange, "SESSION_DATE": parsed.date().isoformat(),
            "SESSION_STATUS": status, "SOURCE": f"{source_file}#{digest}",
            "VERIFICATION_STATUS": "VERIFIED",
        })
        actual_sources.add(key)
    for key, item in official_lookup.items():
        exchange, session_date = key
        status = _text(item.get("SESSION_STATUS")).upper()
        source = _text(item.get("SOURCE"))
        if status == "HOLIDAY":
            rows.append({
                "EXCHANGE": exchange, "SESSION_DATE": session_date.isoformat(),
                "SESSION_STATUS": "HOLIDAY", "SOURCE": source,
                "VERIFICATION_STATUS": "VERIFIED",
            })
        elif status == "SPECIAL_OPEN" and key not in actual_sources:
            rows.append({
                "EXCHANGE": exchange, "SESSION_DATE": session_date.isoformat(),
                "SESSION_STATUS": "UNKNOWN", "SOURCE": source,
                "VERIFICATION_STATUS": "PENDING_VERIFICATION",
            })
    for missing in manifest.get("missing_exchange_dates", []):
        exchange = _text(missing.get("exchange")).upper()
        session_date = pd.to_datetime(missing.get("date"), errors="coerce")
        if exchange not in {"NSE", "BSE"} or pd.isna(session_date):
            continue
        key = (exchange, session_date.date())
        if key in official_lookup and _text(official_lookup[key].get("SESSION_STATUS")).upper() == "HOLIDAY":
            continue
        if key in actual_sources:
            continue
        rows.append({
            "EXCHANGE": exchange, "SESSION_DATE": session_date.date().isoformat(),
            "SESSION_STATUS": "UNKNOWN", "SOURCE": _text(missing.get("source")) or
                _text(missing.get("source_file")) or "NO VERIFIED EXCHANGE EOD FILE FOR REQUESTED DATE",
            "VERIFICATION_STATUS": "PENDING_VERIFICATION",
        })
    calendar = pd.DataFrame(rows, columns=CALENDAR_COLUMNS)
    if not calendar.empty:
        calendar = calendar.drop_duplicates(["EXCHANGE", "SESSION_DATE"])
        calendar = calendar.sort_values(["EXCHANGE", "SESSION_DATE"]).reset_index(drop=True)
    return calendar


def download_reference_sources(nse_date=""):
    session = requests.Session()
    session.headers.update(_headers("https://www.nseindia.com/"))
    equity_payload = None
    equity_url = ""
    errors = []
    for url in NSE_EQUITY_URLS:
        try:
            response = session.get(url, timeout=(8, 20))
            response.raise_for_status()
            if response.content and b"SYMBOL" in response.content[:2000].upper():
                equity_payload, equity_url = response.content, url
                break
        except requests.RequestException as exc:
            errors.append(f"{url}: {exc}")
    if equity_payload is None:
        raise RuntimeError("Could not download official NSE EQUITY_L.csv: " + " | ".join(errors))

    if nse_date:
        dates = [datetime.strptime(nse_date, "%d%m%Y").date()]
    else:
        today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
        dates = [today - timedelta(days=i) for i in range(6) if (today - timedelta(days=i)).weekday() < 5]
    mii_payload = None
    mii_date = None
    for day in dates:
        url = NSE_MII_URL.format(date=day.strftime("%d%m%Y"))
        try:
            response = session.get(url, timeout=60)
            if response.status_code == 404:
                continue
            response.raise_for_status()
            mii_payload, mii_date = response.content, day.strftime("%d%m%Y")
            break
        except requests.RequestException as exc:
            errors.append(f"{url}: {exc}")
    if mii_payload is None:
        raise RuntimeError("Could not download a recent official NSE CM-MII security file: " + " | ".join(errors))

    bse_session = requests.Session()
    bse_session.headers.update(_headers("https://www.bseindia.com/"))
    response = bse_session.get(BSE_URL, timeout=(8, 30))
    response.raise_for_status()
    bse_payload = response.content
    bse_member, bse_frame = parse_bse_zip(bse_payload)
    match = re.search(r"BSE_EQ_SCRIP_(\d{8})", bse_member.upper())
    if not match:
        raise ValueError(f"Could not read BSE Scrip Master date from member name: {bse_member}")
    bse_date = datetime.strptime(match.group(1), "%d%m%Y").date()
    mii_frame, _ = parse_nse_gzip(mii_payload)
    equity = parse_nse_equity_list(equity_payload)
    meta = {
        "nse_equity_url": equity_url, "nse_equity_sha256": _sha(equity_payload),
        "nse_equity_retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "nse_mii_url": NSE_MII_URL.format(date=mii_date), "nse_mii_sha256": _sha(mii_payload),
        "nse_mii_source_date": mii_date,
        "bse_url": BSE_URL, "bse_sha256": _sha(bse_payload),
        "bse_member": bse_member, "bse_source_date": bse_date.isoformat(),
    }
    return equity, mii_frame, bse_frame, bse_member, bse_date, meta


def build_reference_data(raw_path=RAW_PRICES, manifest_path=PRICE_MANIFEST, output_dir=OUTPUT_DIR, nse_date=""):
    raw_path, manifest_path, output_dir = Path(raw_path), Path(manifest_path), Path(output_dir)
    if not raw_path.exists():
        raise FileNotFoundError(f"Raw combined EOD Parquet is missing: {raw_path}")
    if not manifest_path.exists():
        raise FileNotFoundError(f"EOD source manifest is missing: {manifest_path}")
    raw = _raw_observations(pd.read_parquet(raw_path))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    equity, mii, bse, bse_member, bse_date, meta = download_reference_sources(nse_date)
    nse_source = f"NSE_EQUITY_L.csv:{meta['nse_equity_url']}:{meta['nse_equity_sha256']}"
    bse_source = f"BSE_SCRIP_MASTER:{bse_member}:{meta['bse_sha256']}"
    nse_rows, nse_quarantine = build_nse_listings(
        equity, mii, raw, nse_source, meta["nse_mii_source_date"]
    )
    bse_rows, bse_quarantine = build_bse_listings(
        bse, raw, bse_source, bse_date
    )
    master = pd.DataFrame(nse_rows + bse_rows, columns=MASTER_COLUMNS)
    if master.empty:
        raise RuntimeError("No verified or pending Main Board listings were produced")
    master["EFFECTIVE_FROM"] = pd.to_datetime(master["EFFECTIVE_FROM"], errors="coerce").dt.strftime("%Y-%m-%d")
    master["EFFECTIVE_TO"] = master["EFFECTIVE_TO"].fillna("")
    if master["EFFECTIVE_FROM"].isna().any() or master["EFFECTIVE_FROM"].eq("").any():
        raise ValueError("Reference builder produced blank effective dates")
    duplicate = master.duplicated(["LISTING_ID", "EFFECTIVE_FROM"], keep=False)
    if duplicate.any():
        raise ValueError("Reference builder produced duplicate listing/effective-date keys")
    calendar = build_calendar(manifest)
    exchanges = set(calendar.loc[calendar["VERIFICATION_STATUS"].eq("VERIFIED"), "EXCHANGE"]) if not calendar.empty else set()
    if exchanges != {"NSE", "BSE"}:
        raise ValueError(f"Verified trading calendar must contain NSE and BSE; found {sorted(exchanges)}")
    quarantine = pd.DataFrame(nse_quarantine + bse_quarantine, columns=QUARANTINE_COLUMNS)
    output_dir.mkdir(parents=True, exist_ok=True)
    master.to_csv(output_dir / "security_master.csv", index=False)
    calendar.to_csv(output_dir / "trading_calendar.csv", index=False)
    quarantine.to_csv(output_dir / "security_master_quarantine.csv", index=False)
    (output_dir / "security_master_source_manifest.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    report = {
        "nse_source_date": meta["nse_mii_source_date"],
        "bse_source_date": meta["bse_source_date"],
        "security_master_rows": int(len(master)),
        "verified_listing_rows": int(master["VERIFICATION_STATUS"].eq("VERIFIED").sum()),
        "pending_listing_rows": int(master["VERIFICATION_STATUS"].eq("PENDING_VERIFICATION").sum()),
        "nse_main_board_rows": int(master["EXCHANGE"].eq("NSE").sum()),
        "bse_main_board_rows": int(master["EXCHANGE"].eq("BSE").sum()),
        "nse_verified_rows": int(((master["EXCHANGE"] == "NSE") & (master["VERIFICATION_STATUS"] == "VERIFIED")).sum()),
        "bse_verified_rows": int(((master["EXCHANGE"] == "BSE") & (master["VERIFICATION_STATUS"] == "VERIFIED")).sum()),
        "security_ids": int(master["SECURITY_ID"].nunique()),
        "dual_listed_security_ids": int(master.groupby("SECURITY_ID")["EXCHANGE"].nunique().gt(1).sum()),
        "quarantined_rows": int(len(quarantine)),
        "calendar_rows": int(len(calendar)),
        "calendar_sessions": calendar.groupby("EXCHANGE")["SESSION_DATE"].nunique().to_dict(),
        "price_adjustment_basis": "UNADJUSTED RAW EXCHANGE EOD; CORPORATE ACTION ADJUSTMENTS NOT APPLIED",
        "limitations": [
            "BSE listing effective dates use first exact EOD observation when the Scrip Master does not provide a listing date; source-snapshot date is used only when no price observation exists.",
            "BSE duplicate ISIN codes require exact EOD code evidence; unresolved duplicates remain quarantined.",
            "Only NSE EQ/BE/BZ and BSE non-SME EQ securities are included in the V1 Main Board master.",
        ],
        "source_metadata": meta,
    }
    (output_dir / "reference_data_build_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-prices", default=str(RAW_PRICES))
    parser.add_argument("--manifest", default=str(PRICE_MANIFEST))
    parser.add_argument("--output-dir", default=str(OUTPUT_DIR))
    parser.add_argument("--nse-date", default="", help="Optional NSE CM-MII date DDMMYYYY; defaults to latest published weekday")
    args = parser.parse_args()
    build_reference_data(args.raw_prices, args.manifest, args.output_dir, args.nse_date)


if __name__ == "__main__":
    main()
