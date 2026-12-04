"""Normalize manually downloaded NSE cash-market EOD files.

This first-stage tool deliberately does not scrape NSE. Download the official
report through the permitted NSE public-report workflow, then pass the file
(or ZIP) to this script. Original source files remain untouched.
"""
from __future__ import annotations

import argparse
import io
import re
import zipfile
from pathlib import Path

import pandas as pd

ALIASES = {
    "trade_date": ["TradDt", "TRADE_DATE", "DATE1", "Date"],
    "symbol": ["TckrSymb", "SYMBOL", "Symbol"],
    "series": ["SctySrs", "SERIES", "Series"],
    "isin": ["ISIN", "ISINCode", "ISIN_CODE"],
    "open": ["OpnPric", "OPEN_PRICE", "Open Price", "OPEN"],
    "high": ["HghPric", "HIGH_PRICE", "High Price", "HIGH"],
    "low": ["LwPric", "LOW_PRICE", "Low Price", "LOW"],
    "close": ["ClsPric", "CLOSE_PRICE", "Close Price", "CLOSE"],
    "prev_close": ["PrvsClsgPric", "PREV_CLOSE", "Prev Close"],
    "volume": ["TtlTradgVol", "TTL_TRDQNTY", "TOTTRDQTY", "Total Traded Quantity"],
    "turnover": ["TtlTrfVal", "TURNOVER_LACS", "TOTTRDVAL", "Turnover"],
    "trades": ["TtlNbOfTxsExctd", "NO_OF_TRADES", "TOTALTRADES", "No. of Trades"],
    "vwap": ["VWAP", "AvgPric", "AVG_PRICE", "Average Price"],
}

REQUIRED = ["trade_date", "symbol", "series", "open", "high", "low", "close", "volume"]


def _clean_name(value: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).strip().lower())


def _read_source(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            candidates = [n for n in archive.namelist() if n.lower().endswith(".csv")]
            if not candidates:
                raise ValueError("ZIP contains no CSV file.")
            # Prefer the largest CSV, normally the final bhavcopy payload.
            member = max(candidates, key=lambda n: archive.getinfo(n).file_size)
            with archive.open(member) as handle:
                return pd.read_csv(handle)
    return pd.read_csv(path)


def normalize_frame(raw: pd.DataFrame) -> pd.DataFrame:
    lookup = {_clean_name(c): c for c in raw.columns}
    selected = {}
    for target, candidates in ALIASES.items():
        for candidate in candidates:
            key = _clean_name(candidate)
            if key in lookup:
                selected[target] = lookup[key]
                break

    missing = [name for name in REQUIRED if name not in selected]
    if missing:
        raise ValueError(
            "Unrecognised NSE file layout. Missing required fields: "
            + ", ".join(missing)
            + ". Source headers: "
            + ", ".join(map(str, raw.columns))
        )

    out = pd.DataFrame()
    for target, source in selected.items():
        out[target] = raw[source]

    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="coerce", dayfirst=True).dt.date
    out["symbol"] = out["symbol"].astype("string").str.strip().str.upper()
    out["series"] = out["series"].astype("string").str.strip().str.upper()

    numeric = ["open", "high", "low", "close", "prev_close", "volume", "turnover", "trades", "vwap"]
    for column in numeric:
        if column in out:
            out[column] = pd.to_numeric(
                out[column].astype("string").str.replace(",", "", regex=False),
                errors="coerce",
            )

    out["source_status"] = "AVAILABLE"
    out.loc[out["trade_date"].isna(), "source_status"] = "NOT AVAILABLE"
    out.loc[out["symbol"].isna() | out["symbol"].eq(""), "source_status"] = "NOT AVAILABLE"

    out["validation_status"] = "VALID"
    bad_date = out["trade_date"].isna()
    bad_identity = out["symbol"].isna() | out["symbol"].eq("")
    missing_ohlc = out[["open", "high", "low", "close"]].isna().any(axis=1)
    invalid_ohlc = (
        (out["high"] < out[["open", "low", "close"]].max(axis=1))
        | (out["low"] > out[["open", "high", "close"]].min(axis=1))
        | (out[["open", "high", "low", "close"]] <= 0).any(axis=1)
    )
    bad_volume = out["volume"].isna() | (out["volume"] < 0)
    out.loc[bad_date | bad_identity | missing_ohlc | invalid_ohlc | bad_volume, "validation_status"] = "REVIEW"

    out["data_status"] = "AVAILABLE"
    out.loc[out["isin"].isna() if "isin" in out else pd.Series(False, index=out.index), "data_status"] = "PENDING VERIFICATION"

    out = out.drop_duplicates(subset=["trade_date", "symbol", "series"], keep="last")
    return out.sort_values(["trade_date", "symbol", "series"], na_position="last").reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Downloaded NSE CSV or ZIP")
    parser.add_argument("--out", type=Path, default=Path("data/processed/nse_eod.parquet"))
    args = parser.parse_args()

    raw = _read_source(args.source)
    normalized = normalize_frame(raw)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    normalized.to_parquet(args.out, index=False)

    print(f"Input rows: {len(raw)}")
    print(f"Output rows: {len(normalized)}")
    print(f"Valid rows: {(normalized['validation_status'] == 'VALID').sum()}")
    print(f"Review rows: {(normalized['validation_status'] == 'REVIEW').sum()}")
    print(f"Output: {args.out}")


if __name__ == "__main__":
    main()
