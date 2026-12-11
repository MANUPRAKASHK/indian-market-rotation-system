#!/usr/bin/env python3
"""Reconcile raw NSE/BSE EOD observations to the verified security master.

Identity matching is exact and exchange-specific: when an exchange code is
present it must match exactly, with ISIN as a conflict check. Exact ISIN fallback
is used only when the source row has no exchange code. Symbol-only matches are
never accepted.
Unmatched or conflicting rows are quarantined rather than promoted.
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
                   "EXCHANGE_SECURITY_CODE", "SYMBOL", "SERIES", "COMPANY_NAME",
                   "EFFECTIVE_FROM", "EFFECTIVE_TO", "LISTING_STATUS",
                   "VERIFICATION_STATUS", "SOURCE"}
PRICE_COLUMNS = ["TRADE_DATE", "SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE",
                 "LISTING_SEGMENT", "EXCHANGE_SECURITY_CODE", "SYMBOL", "SERIES",
                 "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME",
                 "PRICE_ADJUSTMENT_STATUS", "PRICE_SOURCE", "SOURCE_FILE_SHA256",
                 "VERIFICATION_STATUS"]
QUARANTINE_COLUMNS = ["EXCHANGE", "TRADE_DATE", "SYMBOL", "SERIES", "INSTRUMENT_CODE",
                      "ISIN", "SOURCE_FILE", "SOURCE_SHA256", "QUARANTINE_REASON"]


def reconcile_prices(raw, master):
    if REQUIRED_RAW - set(raw.columns):
        raise ValueError(f"raw EOD input missing: {sorted(REQUIRED_RAW - set(raw.columns))}")
    if REQUIRED_MASTER - set(master.columns):
        raise ValueError(f"security master missing: {sorted(REQUIRED_MASTER - set(master.columns))}")
    r = raw.copy()
    m = master.copy()
    r["trade_date"] = pd.to_datetime(r["trade_date"], errors="coerce")
    m["EFFECTIVE_FROM"] = pd.to_datetime(m["EFFECTIVE_FROM"], errors="coerce")
    m["EFFECTIVE_TO"] = pd.to_datetime(m["EFFECTIVE_TO"], errors="coerce")
    for col in ("exchange",):
        r[col] = r[col].astype(str).str.upper().str.strip()
    for col in ("EXCHANGE", "LISTING_SEGMENT", "VERIFICATION_STATUS"):
        m[col] = m[col].astype(str).str.upper().str.strip()
    for col in ("instrument_code", "isin", "symbol", "series"):
        if col not in r:
            r[col] = pd.NA
        r[col] = r[col].astype("string").str.strip()
    for col in ("EXCHANGE_SECURITY_CODE", "ISIN", "SYMBOL", "SERIES"):
        m[col] = m[col].astype("string").str.strip()
    m["LISTING_STATUS"] = m["LISTING_STATUS"].astype(str).str.upper().str.strip()
    m["LISTING_SEGMENT"] = m["LISTING_SEGMENT"].astype(str).str.upper().str.strip()
    m = m[(m["VERIFICATION_STATUS"] == "VERIFIED") &
          (m["LISTING_STATUS"] == "ACTIVE") &
          (m["LISTING_SEGMENT"] == "MAIN_BOARD") &
          m["EFFECTIVE_FROM"].notna() & m["SOURCE"].notna() &
          m["SOURCE"].astype(str).str.strip().ne("")]
    if m.duplicated(["LISTING_ID", "EFFECTIVE_FROM"]).any():
        raise ValueError("Duplicate verified security-master listing/effective-from rows")
    def clean_text(value):
        return "" if pd.isna(value) else str(value).strip()
    prices, quarantine = [], []
    for row in r.itertuples(index=False):
        trade_date = pd.to_datetime(getattr(row, "trade_date"), errors="coerce")
        exchange = clean_text(getattr(row, "exchange")).upper()
        code = clean_text(getattr(row, "instrument_code"))
        isin = clean_text(getattr(row, "isin")).upper()
        source_file = clean_text(getattr(row, "source_file", ""))
        source_hash = clean_text(getattr(row, "source_sha256", ""))
        reason = None
        if pd.isna(trade_date):
            reason = "INVALID_TRADE_DATE"
        elif str(getattr(row, "validation_status", "")).upper() != "VALID":
            reason = "SOURCE_ROW_NOT_VALID"
        elif not code and not isin:
            reason = "NO_EXCHANGE_CODE_OR_ISIN; SYMBOL_MATCH_PROHIBITED"
        candidates = m[(m["EXCHANGE"] == exchange) &
                       (m["EFFECTIVE_FROM"] <= trade_date) &
                       (m["EFFECTIVE_TO"].isna() | (m["EFFECTIVE_TO"] > trade_date))]
        if reason is None:
            if code:
                candidates = candidates[candidates["EXCHANGE_SECURITY_CODE"].eq(code)]
                if candidates.empty:
                    reason = "NO_VERIFIED_MASTER_MATCH_FOR_EXACT_EXCHANGE_CODE"
                elif isin:
                    conflict = candidates["ISIN"].notna() & candidates["ISIN"].ne("") & candidates["ISIN"].str.upper().ne(isin)
                    if conflict.any():
                        reason = "EXCHANGE_CODE_ISIN_CONFLICT"
            elif isin:
                candidates = candidates[candidates["ISIN"].str.upper().eq(isin)]
            else:
                candidates = candidates.iloc[0:0]
            if reason is None and len(candidates) == 0:
                reason = "NO_VERIFIED_MASTER_MATCH"
            elif reason is None and len(candidates) > 1:
                reason = "AMBIGUOUS_VERIFIED_MASTER_MATCH"
        if reason:
            quarantine.append({"EXCHANGE": exchange, "TRADE_DATE": trade_date.date().isoformat() if pd.notna(trade_date) else "",
                               "SYMBOL": getattr(row, "symbol", ""), "SERIES": getattr(row, "series", ""),
                               "INSTRUMENT_CODE": code, "ISIN": isin, "SOURCE_FILE": source_file,
                               "SOURCE_SHA256": source_hash, "QUARANTINE_REASON": reason})
            continue
        master_row = candidates.iloc[0]
        prices.append({
            "TRADE_DATE": trade_date, "SECURITY_ID": master_row["SECURITY_ID"],
            "LISTING_ID": master_row["LISTING_ID"], "ISIN": master_row["ISIN"],
            "EXCHANGE": exchange, "LISTING_SEGMENT": master_row["LISTING_SEGMENT"],
            "EXCHANGE_SECURITY_CODE": master_row["EXCHANGE_SECURITY_CODE"],
            "SYMBOL": getattr(row, "symbol"), "SERIES": getattr(row, "series"),
            "OPEN": getattr(row, "open"), "HIGH": getattr(row, "high"),
            "LOW": getattr(row, "low"), "CLOSE": getattr(row, "close"),
            "VOLUME": getattr(row, "volume"),
            "PRICE_ADJUSTMENT_STATUS": getattr(row, "price_adjustment_status"),
            "PRICE_SOURCE": source_file,
            "SOURCE_FILE_SHA256": source_hash,
            "VERIFICATION_STATUS": "VERIFIED",
        })
    output = pd.DataFrame(prices, columns=PRICE_COLUMNS)
    if not output.empty:
        duplicate = output.duplicated(["TRADE_DATE", "LISTING_ID"], keep=False)
        if duplicate.any():
            # Preserve all observations but make the conflicting records fail closed.
            output.loc[duplicate, "VERIFICATION_STATUS"] = "DATA QUALITY ERROR"
    return output, pd.DataFrame(quarantine, columns=QUARANTINE_COLUMNS)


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
    raw, master = pd.read_parquet(args.raw), pd.read_csv(args.master, dtype=str, keep_default_na=False)
    prices, quarantine = reconcile_prices(raw, master)
    out_path, quarantine_path = Path(args.out), Path(args.quarantine)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    quarantine_path.parent.mkdir(parents=True, exist_ok=True)
    prices.to_parquet(out_path, index=False)
    quarantine.to_csv(quarantine_path, index=False)
    report = {"raw_rows": int(len(raw)), "verified_price_rows": int(len(prices)),
              "quarantined_rows": int(len(quarantine)),
              "quarantine_reasons": quarantine["QUARANTINE_REASON"].value_counts().to_dict(),
              "exchanges": sorted(prices["EXCHANGE"].unique().tolist()) if not prices.empty else [],
              "adjustment_basis": "UNADJUSTED RAW EXCHANGE EOD; CORPORATE ACTION ADJUSTMENTS NOT APPLIED"}
    out_path.with_suffix(".manifest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
