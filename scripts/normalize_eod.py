"""Combine NSE and BSE daily files into one validated Parquet price store.

Usage:
  python scripts/normalize_eod.py --input NSE=path/to/nse_bhavcopy.zip --input BSE=path/to/bse_bhavcopy.zip

This is a simple Stage 1 ingestion entry point. It does not infer identities,
adjust historical prices, or silently discard duplicate observations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

if __package__:\n    from .normalize_nse_eod import normalize_frame, read_source\nelse:  # direct CLI execution: python scripts/normalize_eod.py\n    from normalize_nse_eod import normalize_frame, read_source

DEFAULT_OUT = Path("data/processed/eod_prices.parquet")


def parse_input(value: str) -> tuple[str, Path]:
    if "=" not in value:
        raise argparse.ArgumentTypeError("Input must be EXCHANGE=PATH, e.g. NSE=data/raw/nse.zip")
    exchange, path = value.split("=", 1)
    exchange = exchange.strip().upper()
    if exchange not in {"NSE", "BSE"}:
        raise argparse.ArgumentTypeError("Exchange must be NSE or BSE")
    source = Path(path.strip())
    if not source.is_file():
        raise argparse.ArgumentTypeError(f"Source file does not exist: {source}")
    return exchange, source


def combine_frames(frames: list[pd.DataFrame], existing: pd.DataFrame | None = None) -> pd.DataFrame:
    """Combine observations without dropping duplicates; mark all duplicate keys for review."""
    parts = ([existing] if existing is not None and not existing.empty else []) + frames
    if not parts:
        raise ValueError("No normalized price data supplied")
    combined = pd.concat(parts, ignore_index=True, sort=False)
    for column in ("exchange", "trade_date", "symbol", "series"):
        if column not in combined:
            raise ValueError(f"Normalized input missing required column: {column}")
    instrument = combined.get("instrument_code", pd.Series(pd.NA, index=combined.index)).astype("string").str.strip()
    fallback = combined["symbol"].astype("string").str.strip() + "|" + combined["series"].astype("string").str.strip()
    combined["_identity_key"] = instrument.where(instrument.notna() & instrument.ne(""), fallback)
    duplicate = combined.duplicated(["exchange", "trade_date", "_identity_key"], keep=False)
    if "validation_status" not in combined:
        combined["validation_status"] = "VALID"
    combined.loc[duplicate, "validation_status"] = "REVIEW"
    combined = combined.drop(columns=["_identity_key"])
    return combined.sort_values(["trade_date", "exchange", "symbol", "series"], na_position="last").reset_index(drop=True)


def run(inputs: list[tuple[str, Path]], output: Path, append: bool = True) -> dict:
    normalized = []
    manifest_sources = []
    for exchange, path in inputs:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        raw, member = read_source(path)
        frame = normalize_frame(raw, member, digest, exchange=exchange)
        normalized.append(frame)
        manifest_sources.append({
            "exchange": exchange,
            "source_file": str(path),
            "archive_member": member,
            "sha256": digest,
            "rows": int(len(raw)),
        })
    existing = pd.read_parquet(output) if append and output.exists() else None
    combined = combine_frames(normalized, existing)
    output.parent.mkdir(parents=True, exist_ok=True)
    combined.to_parquet(output, index=False)
    summary = {
        "output": str(output),
        "input_sources": manifest_sources,
        "total_rows": int(len(combined)),
        "valid_rows": int(combined["validation_status"].eq("VALID").sum()),
        "review_rows": int(combined["validation_status"].eq("REVIEW").sum()),
        "exchanges": sorted(combined["exchange"].dropna().astype(str).unique().tolist()),
        "price_adjustment_status": "UNKNOWN_UNTIL_CORPORATE_ACTION_BASIS_IS_VERIFIED",
        "append_mode": bool(append),
    }
    output.with_suffix(".manifest.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", action="append", type=parse_input, required=True,
                        help="Repeat once per source: --input NSE=file.zip --input BSE=file.zip")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--replace", action="store_true",
                        help="Replace the existing Parquet store instead of appending")
    args = parser.parse_args()
    print(json.dumps(run(args.input, args.out, append=not args.replace), indent=2))


if __name__ == "__main__":
    main()
