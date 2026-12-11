#!/usr/bin/env python3
"""Reconcile raw NSE/BSE EOD observations to the verified security master.

Identity matching is exact and exchange-specific: exchange security code first,
then exact ISIN. Symbol-only matches are never accepted. Unmatched or conflicting
rows are quarantined rather than promoted.
"""
import argparse
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_INPUT = ROOT / "data" / "processed" / "eod_prices.parquet"
MASTER_INPUT = ROOT / "data" / "reference" / "security_master.csv"
OUTPUT = ROOT / "data" / "normalized" / "security_prices.parquet"
QUARANTINE = ROOT / "data" / "quarantine" / "unmatched_eod_prices.csv"
REQUIRED_RAW = {"exchange", "trade_date", "symbol", "series", "open", "high", "low",
                "close", "volume", "validation_status", "price_adjustment_status"}
REQUIRED_MASTER = {"SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE", "LISTING_SEGMENT",
                   "EXCHANGE_SECURITY_CODE", "SYMBOL", "SERIES", "EFFECTIVE_FROM",
                   "EFFECTIVE_TO", "VERIFICATION_STATUS", "SOURCE"}
PRICE_COLUMNS = ["TRADE_DATE", "SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE",
                 "LISTING_SEGMENT", "EXCHANGE_SECURITY_CODE", "SYMBOL", "SERIES",
                 "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME",
                 "PRICE_ADJUSTMENT_STATUS", "PRICE_SOURCE", "VERIFICATION_STATUS"]
QUARANTINE_COLUMNS = ["EXCHANGE", "TRADE_DATE", "SYMBOL", "SERIES", "INSTRUMENT_CODE",
                      "ISIN", "SOURCE_FILE", "SOURCE_SHA256", "QUARANTINE_REASON"]


def clean_text(value):
    return "" if pd.isna(value) else str(value).strip()


def build_master_lookup(master):
    """Index verified master records once; avoid scanning the full master per EOD row."""
    if REQUIRED_MASTER - set(master.columns):
        raise ValueError(f"security master missing: {sorted(REQUIRED_MASTER - set(master.columns))}")
    m = master.copy()
    for col in ("EXCHANGE", "LISTING_SEGMENT", "VERIFICATION_STATUS"):
        m[col] = m[col].astype(str).str.upper().str.strip()
    for col in ("EXCHANGE_SECURITY_CODE", "ISIN", "SYMBOL", "SERIES"):
        m[col] = m[col].astype("string").str.strip()
    m["EFFECTIVE_FROM"] = pd.to_datetime(m["EFFECTIVE_FROM"], errors="coerce")
    m["EFFECTIVE_TO"] = pd.to_datetime(m["EFFECTIVE_TO"], errors="coerce")
    m = m[(m["VERIFICATION_STATUS"] == "VERIFIED") &
          m["EFFECTIVE_FROM"].notna() & m["SOURCE"].astype(str).str.strip().ne("")]
    if m.duplicated(["LISTING_ID", "EFFECTIVE_FROM"]).any():
        raise ValueError("Duplicate verified security-master listing/effective-from rows")
    by_code, by_isin = {}, {}
    for record in m.to_dict(orient="records"):
        exchange = record["EXCHANGE"]
        code = clean_text(record["EXCHANGE_SECURITY_CODE"])
        isin = clean_text(record["ISIN"]).upper()
        if code:
            by_code.setdefault((exchange, code), []).append(record)
        if isin:
            by_isin.setdefault((exchange, isin), []).append(record)
    return by_code, by_isin


def active_candidates(records, trade_date):
    return [
        record for record in records
        if record["EFFECTIVE_FROM"] <= trade_date and
        (pd.isna(record["EFFECTIVE_TO"]) or record["EFFECTIVE_TO"] >= trade_date)
    ]


def reconcile_prices(raw, master, lookup=None):
    if REQUIRED_RAW - set(raw.columns):
        raise ValueError(f"raw EOD input missing: {sorted(REQUIRED_RAW - set(raw.columns))}")
    by_code, by_isin = lookup if lookup is not None else build_master_lookup(master)
    r = raw.copy()
    r["trade_date"] = pd.to_datetime(r["trade_date"], errors="coerce")
    r["exchange"] = r["exchange"].astype(str).str.upper().str.strip()
    for col in ("instrument_code", "isin", "symbol", "series"):
        if col not in r:
            r[col] = pd.NA
        r[col] = r[col].astype("string").str.strip()
    prices, quarantine = [], []
    for row in r.itertuples(index=False):
        trade_date = getattr(row, "trade_date")
        exchange = clean_text(getattr(row, "exchange")).upper()
        code = clean_text(getattr(row, "instrument_code"))
        isin = clean_text(getattr(row, "isin")).upper()
        source_file = clean_text(getattr(row, "source_file", ""))
        source_hash = clean_text(getattr(row, "source_sha256", ""))
        reason = None
        master_record = None
        if pd.isna(trade_date):
            reason = "INVALID_TRADE_DATE"
        elif clean_text(getattr(row, "validation_status", "")).upper() != "VALID":
            reason = "SOURCE_ROW_NOT_VALID"
        elif not code and not isin:
            reason = "NO_EXCHANGE_CODE_OR_ISIN; SYMBOL_MATCH_PROHIBITED"
        else:
            code_matches = active_candidates(by_code.get((exchange, code), []), trade_date) if code else []
            if code_matches:
                if isin and any(clean_text(x["ISIN"]).upper() and clean_text(x["ISIN"]).upper() != isin
                                for x in code_matches):
                    reason = "EXCHANGE_CODE_ISIN_CONFLICT"
                elif len(code_matches) > 1:
                    reason = "AMBIGUOUS_VERIFIED_MASTER_MATCH"
                else:
                    master_record = code_matches[0]
            elif isin:
                isin_matches = active_candidates(by_isin.get((exchange, isin), []), trade_date)
                if not isin_matches:
                    reason = ("NO_VERIFIED_MASTER_MATCH_FOR_EXACT_EXCHANGE_CODE"
                              if code else "NO_VERIFIED_MASTER_MATCH_FOR_EXACT_ISIN")
                elif len(isin_matches) > 1:
                    reason = "AMBIGUOUS_VERIFIED_MASTER_MATCH"
                else:
                    master_record = isin_matches[0]
            else:
                reason = "NO_VERIFIED_MASTER_MATCH"
        if reason:
            quarantine.append((
                exchange, trade_date.date().isoformat() if pd.notna(trade_date) else "",
                clean_text(getattr(row, "symbol", "")), clean_text(getattr(row, "series", "")),
                code, isin, source_file, source_hash, reason,
            ))
            continue
        prices.append((
            trade_date, master_record["SECURITY_ID"], master_record["LISTING_ID"],
            master_record["ISIN"], exchange, master_record["LISTING_SEGMENT"],
            master_record["EXCHANGE_SECURITY_CODE"], clean_text(getattr(row, "symbol")),
            clean_text(getattr(row, "series")), getattr(row, "open"), getattr(row, "high"),
            getattr(row, "low"), getattr(row, "close"), getattr(row, "volume"),
            clean_text(getattr(row, "price_adjustment_status")),
            f"{source_file}#{source_hash}", "VERIFIED",
        ))
    output = pd.DataFrame.from_records(prices, columns=PRICE_COLUMNS)
    quarantine_frame = pd.DataFrame.from_records(quarantine, columns=QUARANTINE_COLUMNS)
    if not output.empty:
        duplicate = output.duplicated(["TRADE_DATE", "LISTING_ID"], keep=False)
        if duplicate.any():
            output.loc[duplicate, "VERIFICATION_STATUS"] = "DATA QUALITY ERROR"
    return output, quarantine_frame


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", default=str(RAW_INPUT))
    ap.add_argument("--master", default=str(MASTER_INPUT))
    ap.add_argument("--out", default=str(OUTPUT))
    ap.add_argument("--quarantine", default=str(QUARANTINE))
    args = ap.parse_args()
    if not Path(args.raw).exists():
        raise SystemExit(f"Raw EOD Parquet not found: {args.raw}")
    if not Path(args.master).exists():
        raise SystemExit(f"Verified security master not found: {args.master}; no symbol-based matching will be attempted.")
    raw = pd.read_parquet(args.raw)
    master = pd.read_csv(args.master, dtype=str, keep_default_na=False)
    lookup = build_master_lookup(master)
    prices, quarantine = reconcile_prices(raw, master, lookup)
    out_path, quarantine_path = Path(args.out), Path(args.quarantine)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    quarantine_path.parent.mkdir(parents=True, exist_ok=True)
    prices.to_parquet(out_path, index=False)
    quarantine.to_csv(quarantine_path, index=False)
    report = {"raw_rows": int(len(raw)), "verified_price_rows": int(len(prices)),
              "quarantined_rows": int(len(quarantine)),
              "quarantine_reasons": quarantine["QUARANTINE_REASON"].value_counts().to_dict(),
              "exchanges": sorted(prices["EXCHANGE"].unique().tolist()) if not prices.empty else [],
              "adjustment_basis": "UNADJUSTED SOURCE PRICES; NO CORPORATE-ACTION FACTORS ASSUMED"}
    out_path.with_suffix(".manifest.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
