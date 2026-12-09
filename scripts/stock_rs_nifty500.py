#!/usr/bin/env python3
"""Calculate NSE stock relative strength versus Nifty 500.

RS is stock return minus Nifty 500 return in percentage points, measured over
identical aligned trading dates. Missing history is never filled or treated as zero.

Inputs:
  --stock-master: output of scripts/build_stock_master.py
  --bhav:          NSE historical EOD rows with DATE,SYMBOL,SERIES,CLOSE
  --indices:       NSE index history with DATE,INDEX,CLOSE
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MASTER = ROOT / "data/reference/unified_stock_master.csv"
DEFAULT_BHAV = ROOT / "data/bhav_master.csv"
DEFAULT_INDICES = ROOT / "data/index_master.csv"
DEFAULT_OUT = ROOT / "data/stock_rs_vs_nifty500.csv"
BENCHMARK = "Nifty 500"
WINDOWS = (5, 30, 60, 123)


def _load_csv(path: str | Path, required: set[str]) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Required input not found: {path}")
    frame = pd.read_csv(path, dtype={"SYMBOL": str, "SERIES": str, "nse_symbol": str, "nse_series": str})
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{path} missing required columns: {sorted(missing)}")
    return frame


def calculate(stock_master: pd.DataFrame, bhav: pd.DataFrame,
              indices: pd.DataFrame, benchmark: str = BENCHMARK) -> pd.DataFrame:
    master_required = {"isin", "company_name", "nse_symbol", "nse_series", "segment"}
    bhav_required = {"DATE", "SYMBOL", "SERIES", "CLOSE"}
    index_required = {"DATE", "INDEX", "CLOSE"}
    for label, frame, required in (
        ("stock master", stock_master, master_required),
        ("bhav history", bhav, bhav_required),
        ("index history", indices, index_required),
    ):
        missing = required - set(frame.columns)
        if missing:
            raise ValueError(f"{label} missing required columns: {sorted(missing)}")

    master = stock_master.copy()
    master["nse_symbol"] = master["nse_symbol"].fillna("").astype(str).str.strip().str.upper()
    master["nse_series"] = master["nse_series"].fillna("").astype(str).str.strip().str.upper()
    master = master[(master.nse_symbol != "") & (master.nse_series != "")].copy()
    if master.duplicated(["isin"]).any():
        raise ValueError("Stock master contains duplicate ISINs; resolve identity conflicts first.")

    prices = bhav.copy()
    prices["DATE"] = pd.to_datetime(prices["DATE"], errors="coerce")
    prices["SYMBOL"] = prices["SYMBOL"].fillna("").astype(str).str.strip().str.upper()
    prices["SERIES"] = prices["SERIES"].fillna("").astype(str).str.strip().str.upper()
    prices["CLOSE"] = pd.to_numeric(prices["CLOSE"], errors="coerce")
    prices = prices.dropna(subset=["DATE"])
    prices = prices[prices["CLOSE"].gt(0)]
    prices = prices.drop_duplicates(["DATE", "SYMBOL", "SERIES"], keep="last")

    idx = indices.copy()
    idx["DATE"] = pd.to_datetime(idx["DATE"], errors="coerce")
    idx["INDEX"] = idx["INDEX"].astype(str).str.strip()
    idx["CLOSE"] = pd.to_numeric(idx["CLOSE"], errors="coerce")
    idx = idx.dropna(subset=["DATE"])
    idx = idx[(idx["INDEX"] == benchmark) & idx["CLOSE"].gt(0)]
    idx = idx.drop_duplicates(["DATE"], keep="last").sort_values("DATE")
    if idx.empty:
        raise ValueError(f"Benchmark '{benchmark}' is missing from index history.")
    benchmark_px = idx.set_index("DATE")["CLOSE"]

    latest_date = idx["DATE"].max()
    output = []
    for security in master.itertuples(index=False):
        symbol = security.nse_symbol
        series = security.nse_series
        hist = prices[(prices["SYMBOL"] == symbol) & (prices["SERIES"] == series)][["DATE", "CLOSE"]]
        aligned = hist.set_index("DATE")["CLOSE"].to_frame("STOCK").join(
            benchmark_px.rename("BENCHMARK"), how="inner"
        ).dropna().sort_index()
        row = {
            "AS_OF_DATE": latest_date.date().isoformat(),
            "ISIN": security.isin,
            "COMPANY_NAME": security.company_name,
            "SYMBOL": symbol,
            "SERIES": series,
            "SEGMENT": security.segment,
            "STOCK_CLOSE": pd.NA,
            "NIFTY500_CLOSE": pd.NA,
            "ALIGNED_SESSIONS": len(aligned),
        }
        if not aligned.empty:
            last_date = aligned.index.max()
            row["AS_OF_DATE"] = last_date.date().isoformat()
            row["STOCK_CLOSE"] = aligned.loc[last_date, "STOCK"]
            row["NIFTY500_CLOSE"] = aligned.loc[last_date, "BENCHMARK"]
        for window in WINDOWS:
            stock_col = f"STOCK_RETURN_{window}D_PCT"
            bench_col = f"NIFTY500_RETURN_{window}D_PCT"
            rs_col = f"RS_VS_NIFTY500_{window}D_PP"
            if len(aligned) > window:
                current = aligned.iloc[-1]
                base = aligned.iloc[-(window + 1)]
                stock_return = (current["STOCK"] / base["STOCK"] - 1) * 100
                benchmark_return = (current["BENCHMARK"] / base["BENCHMARK"] - 1) * 100
                row[stock_col] = stock_return
                row[bench_col] = benchmark_return
                row[rs_col] = stock_return - benchmark_return
            else:
                row[stock_col] = pd.NA
                row[bench_col] = pd.NA
                row[rs_col] = pd.NA
        row["DATA_STATUS"] = (
            "NO_PRICE_SERIES" if aligned.empty else
            "AVAILABLE" if len(aligned) > 5 else
            "INSUFFICIENT_HISTORY"
        )
        output.append(row)

    columns = [
        "AS_OF_DATE", "ISIN", "COMPANY_NAME", "SYMBOL", "SERIES", "SEGMENT",
        "STOCK_CLOSE", "NIFTY500_CLOSE", "ALIGNED_SESSIONS",
    ]
    for window in WINDOWS:
        columns.extend([
            f"STOCK_RETURN_{window}D_PCT",
            f"NIFTY500_RETURN_{window}D_PCT",
            f"RS_VS_NIFTY500_{window}D_PP",
        ])
    columns.append("DATA_STATUS")
    result = pd.DataFrame(output, columns=columns)
    if not result.empty:
        result = result.sort_values(
            "RS_VS_NIFTY500_123D_PP", ascending=False, na_position="last"
        ).reset_index(drop=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock-master", default=str(DEFAULT_MASTER))
    parser.add_argument("--bhav", default=str(DEFAULT_BHAV))
    parser.add_argument("--indices", default=str(DEFAULT_INDICES))
    parser.add_argument("--benchmark", default=BENCHMARK)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()

    master = _load_csv(args.stock_master, {"isin", "company_name", "nse_symbol", "nse_series", "segment"})
    bhav = _load_csv(args.bhav, {"DATE", "SYMBOL", "SERIES", "CLOSE"})
    indices = _load_csv(args.indices, {"DATE", "INDEX", "CLOSE"})
    result = calculate(master, bhav, indices, args.benchmark)
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output, index=False)
    print(f"Stock rows: {len(result)}")
    print(f"5D RS available: {result['RS_VS_NIFTY500_5D_PP'].notna().sum()}")
    print(f"30D RS available: {result['RS_VS_NIFTY500_30D_PP'].notna().sum()}")
    print(f"60D RS available: {result['RS_VS_NIFTY500_60D_PP'].notna().sum()}")
    print(f"123D RS available: {result['RS_VS_NIFTY500_123D_PP'].notna().sum()}")
    print(f"Output: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
