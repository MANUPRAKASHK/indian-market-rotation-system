#!/usr/bin/env python3
"""Build one simple NSE+BSE normalized EOD Parquet store from downloaded files.

Put CSV/ZIP files under data/raw/NSE and data/raw/BSE, then run:
  python scripts/ingest_eod_folder.py

No identity ledger, guessed identifier conversion, corporate-action adjustment,
or network scraping is performed. Uncertain rows are retained and flagged.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from scripts.normalize_nse_eod import normalize_frame, read_source

ROOT = Path(__file__).resolve().parents[1]
RAW_ROOT = ROOT / "data" / "raw"
OUTPUT = ROOT / "data" / "processed" / "eod_prices.parquet"
SUMMARY = ROOT / "data" / "processed" / "eod_validation_summary.csv"
MANIFEST = ROOT / "data" / "processed" / "eod_manifest.json"
SUPPORTED = {".csv", ".zip"}


def _identity_key(frame: pd.DataFrame) -> pd.Series:
    code = frame.get("instrument_code", pd.Series("", index=frame.index)).fillna("").astype(str).str.strip()
    fallback = frame["symbol"].fillna("").astype(str) + "|" + frame["series"].fillna("").astype(str)
    return frame["exchange"].astype(str) + "|" + code.where(code.ne(""), fallback)


def ingest_folder(raw_root: Path = RAW_ROOT, output: Path = OUTPUT):
    frames = []
    source_manifest = []
    for exchange in ("NSE", "BSE"):
        folder = raw_root / exchange
        if not folder.exists():
            continue
        for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            raw, member = read_source(path)
            normalized = normalize_frame(raw, member, digest, exchange=exchange)
            normalized["source_path"] = str(path.relative_to(raw_root))
            frames.append(normalized)
            source_manifest.append({
                "exchange": exchange,
                "source_path": str(path.relative_to(raw_root)),
                "source_member": member,
                "sha256": digest,
                "input_rows": int(len(raw)),
                "normalized_rows": int(len(normalized)),
            })
    if not frames:
        raise FileNotFoundError(
            f"No CSV/ZIP EOD files found. Add files under {raw_root}/NSE and/or {raw_root}/BSE."
        )

    prices = pd.concat(frames, ignore_index=True, sort=False)
    identity = _identity_key(prices)
    duplicate = pd.DataFrame({
        "exchange": prices["exchange"],
        "trade_date": prices["trade_date"],
        "identity": identity,
    }).duplicated(["exchange", "trade_date", "identity"], keep=False)
    prices.loc[duplicate, "validation_status"] = "REVIEW"

    prices = prices.sort_values(
        ["exchange", "trade_date", "symbol", "series", "source_path"],
        na_position="last",
    ).reset_index(drop=True)

    output.parent.mkdir(parents=True, exist_ok=True)
    summary_path = output.with_name("eod_validation_summary.csv")
    manifest_path = output.with_name("eod_manifest.json")
    prices.to_parquet(output, index=False)
    summary = (
        prices.groupby(["exchange", "trade_date", "validation_status"], dropna=False)
        .size().rename("rows").reset_index()
    )
    summary.to_csv(summary_path, index=False)
    manifest = {
        "status": "NORMALIZED_WITH_REVIEW_FLAGS",
        "rows": int(len(prices)),
        "valid_rows": int(prices["validation_status"].eq("VALID").sum()),
        "review_rows": int(prices["validation_status"].eq("REVIEW").sum()),
        "exchanges_present": sorted(prices["exchange"].dropna().unique().tolist()),
        "first_trade_date": str(prices["trade_date"].min()),
        "last_trade_date": str(prices["trade_date"].max()),
        "price_adjustment_status": "UNKNOWN",
        "source_files": source_manifest,
        "parquet": str(output),
        "validation_summary": str(summary_path),
        "rules": [
            "Rows are kept exchange-specific; NSE and BSE prices are never merged.",
            "ISIN and exchange instrument identifiers are preserved as supplied.",
            "No arithmetic identifier conversion or symbol-only cross-exchange merge is performed.",
            "Duplicate date/instrument rows are retained and flagged REVIEW, not silently dropped.",
            "Missing identifiers and invalid OHLC/volume rows remain visible with review status.",
            "Prices are not corporate-action adjusted; adjustment basis remains UNKNOWN.",
            "Only rows marked VALID should be used for downstream calculations until review is resolved.",
        ],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return prices, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path, default=RAW_ROOT)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args()
    prices, manifest = ingest_folder(args.raw_root, args.out)
    print(json.dumps({
        "rows": manifest["rows"],
        "valid_rows": manifest["valid_rows"],
        "review_rows": manifest["review_rows"],
        "exchanges_present": manifest["exchanges_present"],
        "first_trade_date": manifest["first_trade_date"],
        "last_trade_date": manifest["last_trade_date"],
        "parquet": manifest["parquet"],
        "summary": manifest["validation_summary"],
    }, indent=2))


if __name__ == "__main__":
    main()
