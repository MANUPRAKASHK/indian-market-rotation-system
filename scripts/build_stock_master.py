#!/usr/bin/env python3
"""Build a unified NSE/BSE equity security master from official exchange CSV exports.

The script deliberately ingests downloaded source files rather than scraping exchange
websites. NSE main-board and SME lists are separate inputs; BSE main-board and SME
lists are optional separate inputs. Records are merged by ISIN where available.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "data" / "reference" / "unified_stock_master.csv"
DEFAULT_CLASSIFICATION = ROOT / "data" / "reference" / "security_industry_mapping.csv"

ALIASES = {
    "symbol": ["SYMBOL", "TRADING SYMBOL", "SECURITY ID", "SCRIP ID", "INSTRUMENT CODE"],
    "company_name": ["NAME OF COMPANY", "COMPANY NAME", "ISSUER NAME", "SECURITY NAME", "SCRIP NAME", "NAME"],
    "isin": ["ISIN NUMBER", "ISIN NO", "ISIN", "ISIN CODE", "ISINCODE"],
    "series": ["SERIES", "SECURITY SERIES"],
    "bse_scrip_code": ["SECURITY CODE", "SCRIP CODE", "BSE CODE", "SC_CODE", "SCRIP"],
    "security_type": ["SECURITY TYPE FLAG", "SECURITY TYPE", "INSTRUMENT TYPE"],
    "listing_date": ["DATE OF LISTING", "LISTING DATE", "LISTED ON"],
    "listing_status": ["STATUS", "LISTING STATUS"],
    "bse_group": ["GROUP", "GROUP NAME", "SECURITY GROUP"],
}

OUTPUT_COLUMNS = [
    "security_id", "isin", "company_name", "nse_symbol", "nse_series",
    "bse_scrip_code", "bse_security_id", "exchange_listings", "segment",
    "listing_status", "listing_date", "primary_sector_id", "primary_industry_id",
    "secondary_industry_ids", "custom_theme_tags", "official_classification",
    "classification_confidence", "classification_verification_status",
    "source_files", "source_as_of_date", "retrieved_at_utc", "record_status",
]


def _norm_col(value: object) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", str(value).strip().upper()).strip()


def _find_column(columns, aliases):
    lookup = {_norm_col(c): c for c in columns}
    for alias in aliases:
        key = _norm_col(alias)
        if key in lookup:
            return lookup[key]
    return None


def _clean(value) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip()


def read_exchange_file(path: Path, exchange: str, segment: str) -> pd.DataFrame:
    if not path or not Path(path).exists():
        raise FileNotFoundError(f"Source file not found: {path}")
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    selected = {field: _find_column(raw.columns, aliases) for field, aliases in ALIASES.items()}
    if not selected["isin"]:
        raise ValueError(
            f"{path}: could not identify an ISIN column. Headers found: {list(raw.columns)}"
        )
    if not selected["company_name"] and not selected["symbol"] and not selected["bse_scrip_code"]:
        raise ValueError(f"{path}: need at least a company name, symbol or BSE scrip code.")

    rows = []
    for _, source_row in raw.iterrows():
        isin = _clean(source_row[selected["isin"]]).upper() if selected["isin"] else ""
        symbol = _clean(source_row[selected["symbol"]]).upper() if selected["symbol"] else ""
        bse_code = _clean(source_row[selected["bse_scrip_code"]]) if selected["bse_scrip_code"] else ""
        company = _clean(source_row[selected["company_name"]]) if selected["company_name"] else ""
        series = _clean(source_row[selected["series"]]).upper() if selected["series"] else ""
        listing_date = _clean(source_row[selected["listing_date"]]) if selected["listing_date"] else ""
        status = _clean(source_row[selected["listing_status"]]).upper() if selected["listing_status"] else "ACTIVE"
        bse_group = _clean(source_row[selected["bse_group"]]).upper() if selected["bse_group"] else ""
        security_type = _clean(source_row[selected["security_type"]]).upper() if selected["security_type"] else ""
        if exchange == "BSE" and security_type and security_type not in {"EQ", "EQUITY"}:
            continue
        if not (isin or symbol or bse_code):
            continue
        # The exchange's separate active-trading register determines segment. Do not
        # infer SME/Main Board from a ticker, group letter, market cap or company name.
        rows.append({
            "isin": isin,
            "company_name": company,
            "exchange": exchange,
            "segment": segment,
            "nse_symbol": symbol if exchange == "NSE" else "",
            "nse_series": series if exchange == "NSE" else "",
            "bse_scrip_code": bse_code if exchange == "BSE" else "",
            "bse_security_id": symbol if exchange == "BSE" else "",
            "listing_status": status or "ACTIVE",
            "listing_date": listing_date,
            "bse_group": bse_group,
            "source_file": Path(path).name,
        })
    return pd.DataFrame(rows)


def _unique_join(values):
    cleaned = sorted({str(v).strip() for v in values if str(v).strip() and str(v).strip().lower() != "nan"})
    return ";".join(cleaned)


def load_classifications(path: Path) -> pd.DataFrame:
    columns = ["isin", "primary_sector_id", "primary_industry_id",
               "secondary_industry_ids", "custom_theme_tags",
               "official_classification", "confidence_level", "verification_status"]
    if not path or not Path(path).exists():
        return pd.DataFrame(columns=columns)
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if df.empty or "isin" not in df.columns:
        return pd.DataFrame(columns=columns)
    # One current mapping per ISIN. Conflicting duplicate mappings are intentionally
    # left unresolved rather than arbitrarily selecting a sector/theme.
    df["isin"] = df["isin"].astype(str).str.strip().str.upper()
    for col in columns[1:]:
        if col not in df:
            df[col] = ""
    return df[columns].drop_duplicates("isin", keep="last")


def build_master(listings: pd.DataFrame, classifications: pd.DataFrame,
                 as_of_date: str, retrieved_at: str | None = None) -> pd.DataFrame:
    if listings.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)
    retrieved_at = retrieved_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    listings = listings.copy()
    listings["isin"] = listings["isin"].astype(str).str.strip().str.upper()
    # ISIN is the preferred cross-exchange security identity. Missing ISIN records
    # remain exchange-specific and are never merged on company name or ticker.
    listings["security_id"] = listings.apply(
        lambda r: r["isin"] if r["isin"] else
        f'{r["exchange"]}:{r["nse_symbol"] or r["bse_scrip_code"] or r["bse_security_id"]}',
        axis=1,
    )
    rows = []
    for security_id, group in listings.groupby("security_id", sort=True):
        isin_values = _unique_join(group["isin"])
        segments = sorted(set(group["segment"].dropna().astype(str)) - {""})
        segment = segments[0] if len(segments) == 1 else ("REVIEW" if len(segments) > 1 else "NOT AVAILABLE")
        dates = [x for x in group["listing_date"].astype(str) if x and x.lower() != "nan"]
        rows.append({
            "security_id": security_id,
            "isin": isin_values,
            "company_name": next((x for x in group["company_name"] if x), ""),
            "nse_symbol": _unique_join(group["nse_symbol"]),
            "nse_series": _unique_join(group["nse_series"]),
            "bse_scrip_code": _unique_join(group["bse_scrip_code"]),
            "bse_security_id": _unique_join(group["bse_security_id"]),
            "exchange_listings": _unique_join(group["exchange"]),
            "segment": segment,
            "listing_status": _unique_join(group["listing_status"]),
            "listing_date": _unique_join(dates),
            "source_files": _unique_join(group["source_file"]),
            "record_status": "REVIEW" if len(segments) > 1 else "IDENTIFIERS AVAILABLE",
        })
    out = pd.DataFrame(rows)
    if not classifications.empty:
        out = out.merge(classifications, on="isin", how="left", validate="many_to_one")
    else:
        for col in ["primary_sector_id", "primary_industry_id", "secondary_industry_ids",
                    "custom_theme_tags", "official_classification",
                    "confidence_level", "verification_status"]:
            out[col] = ""
    out = out.rename(columns={
        "confidence_level": "classification_confidence",
        "verification_status": "classification_verification_status",
    })
    out["source_as_of_date"] = as_of_date
    out["retrieved_at_utc"] = retrieved_at
    for col in OUTPUT_COLUMNS:
        if col not in out:
            out[col] = ""
    return out[OUTPUT_COLUMNS].sort_values(
        ["segment", "company_name", "isin"], na_position="last"
    ).reset_index(drop=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nse-mainboard", type=Path, help="Downloaded NSE Equity segment CSV")
    parser.add_argument("--nse-sme", type=Path, help="Downloaded NSE SME trading list CSV")
    parser.add_argument("--bse-mainboard", type=Path, help="Downloaded BSE Main Board equity list CSV")
    parser.add_argument("--bse-sme", type=Path, help="Downloaded BSE SME equity list CSV")
    parser.add_argument("--classifications", type=Path, default=DEFAULT_CLASSIFICATION)
    parser.add_argument("--as-of-date", required=True, help="Source snapshot date YYYY-MM-DD")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)

    inputs = [
        (args.nse_mainboard, "NSE", "MAIN_BOARD"),
        (args.nse_sme, "NSE", "SME"),
        (args.bse_mainboard, "BSE", "MAIN_BOARD"),
        (args.bse_sme, "BSE", "SME"),
    ]
    frames = [read_exchange_file(path, exchange, segment)
              for path, exchange, segment in inputs if path]
    if not frames:
        parser.error("Provide at least one exchange source file.")
    listings = pd.concat(frames, ignore_index=True)
    classifications = load_classifications(args.classifications)
    result = build_master(listings, classifications, args.as_of_date)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.out, index=False)
    print(f"Unified security rows: {len(result)}")
    print(f"Main Board: {(result.segment == 'MAIN_BOARD').sum()}")
    print(f"SME: {(result.segment == 'SME').sum()}")
    print(f"Needs review: {(result.record_status == 'REVIEW').sum()}")
    print(f"Classification mapped: {result.primary_industry_id.notna().sum()}")
    print(f"Output: {args.out}")
    print("Note: source snapshot coverage is only as complete as the supplied exchange files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
