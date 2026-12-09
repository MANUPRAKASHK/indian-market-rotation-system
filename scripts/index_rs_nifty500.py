#!/usr/bin/env python3
"""Rank the full NSE index catalogue by relative strength versus Nifty 500.

The catalogue is retained in full. An index receives numeric RS only when its
price series is present on the exact Nifty 500 benchmark sessions for the
selected window; missing observations are never silently skipped or zero-filled.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import pandas as pd
import re

INDEX_ALIASES = {
    "NIFTY INDIA DEFENCE": "NIFTY IND DEFENCE",
    "NIFTY INDIA MANUFACTURING": "NIFTY INDIA MFG",
    "NIFTY INDIA DIGITAL": "NIFTY IND DIGITAL",
    "NIFTY INDIA TOURISM": "NIFTY IND TOURISM",
    "NIFTY CONSUMER DURABLES": "NIFTY CONSR DURBL",
    "NIFTY LARGE MIDCAP 250": "NIFTY LARGEMID250",
    "NIFTY MIDCAP SELECT": "NIFTY MID SELECT",
    "NIFTY SMALLCAP 100": "NIFTY SMLCAP 100",
    "NIFTY SMALLCAP 250": "NIFTY SMLCAP 250",
    "NIFTY SMALLCAP 50": "NIFTY SMLCAP 50",
    "NIFTY TOTAL MARKET": "NIFTY TOTAL MKT",
    "NIFTY CAPITAL MARKETS": "NIFTY CAPITAL MKT",
    "NIFTY FINANCIAL SERVICES": "NIFTY FIN SERVICE",
    "NIFTY OIL GAS": "NIFTY OIL AND GAS",
}


def _normalise_name(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


def _resolve_history_name(requested: str, available: list[str]) -> str | None:
    lookup = {_normalise_name(name): name for name in available}
    key = _normalise_name(requested)
    if key in lookup:
        return lookup[key]
    alias = next((v for k, v in INDEX_ALIASES.items() if _normalise_name(k) == key), None)
    return lookup.get(_normalise_name(alias)) if alias else None

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = (5, 30, 60, 123)
REQUIRED_INDEXES = {"DATE", "INDEX", "CLOSE"}
REQUIRED_REGISTRY = {"index_name", "index_type", "family", "rotation_role"}


def _clean_prices(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["DATE"] = pd.to_datetime(out["DATE"], errors="coerce")
    out["INDEX"] = out["INDEX"].fillna("").astype(str).str.strip()
    out["CLOSE"] = pd.to_numeric(out["CLOSE"], errors="coerce")
    out = out.dropna(subset=["DATE"])
    out = out[out["INDEX"].ne("") & out["CLOSE"].gt(0)]
    return out.drop_duplicates(["DATE", "INDEX"], keep="last")


def calculate_index_rs(index_history: pd.DataFrame, registry: pd.DataFrame,
                       benchmark: str = "Nifty 500") -> pd.DataFrame:
    missing = REQUIRED_INDEXES - set(index_history.columns)
    if missing:
        raise ValueError(f"index history missing columns: {sorted(missing)}")
    missing = REQUIRED_REGISTRY - set(registry.columns)
    if missing:
        raise ValueError(f"index registry missing columns: {sorted(missing)}")
    prices = _clean_prices(index_history)
    series = {name: group.set_index("DATE")["CLOSE"].sort_index()
              for name, group in prices.groupby("INDEX", sort=False)}
    broad = series.get(benchmark)
    if broad is None or broad.empty:
        raise ValueError(f"Benchmark {benchmark!r} is missing from index history.")

    rows = []
    for item in registry.itertuples(index=False):
        name = str(item.index_name).strip()
        history_name = _resolve_history_name(name, list(series.keys()))
        price = series.get(history_name) if history_name else None
        row = {
            "AS_OF_DATE": broad.index.max().date().isoformat(),
            "INDEX_NAME": name, "INDEX_TYPE": str(item.index_type),
            "INDEX_FAMILY": str(item.family), "ROTATION_ROLE": str(item.rotation_role),
            "INDEX_CLOSE": pd.NA, "NIFTY500_CLOSE": pd.NA,
            "PRICE_STATUS": "INDEX_PRICE_HISTORY_UNAVAILABLE",
        }
        if price is not None and not price.empty:
            common = price.index.intersection(broad.index)
            if len(common):
                last_date = common.max()
                row["AS_OF_DATE"] = last_date.date().isoformat()
                row["INDEX_CLOSE"] = price.loc[last_date]
                row["NIFTY500_CLOSE"] = broad.loc[last_date]
                row["PRICE_STATUS"] = ("AVAILABLE" if last_date == broad.index.max()
                                       else "STALE_INDEX_PRICE")
        for window in WINDOWS:
            ic = f"INDEX_RETURN_{window}D_PCT"
            bc = f"NIFTY500_RETURN_{window}D_PCT"
            rc = f"RS_VS_NIFTY500_{window}D_PP"
            sc = f"RS_STATUS_{window}D"
            row[ic] = pd.NA
            row[bc] = pd.NA
            row[rc] = pd.NA
            if price is None or price.empty:
                row[sc] = "NO_INDEX_PRICE_HISTORY"
                continue
            if len(broad) <= window:
                row[sc] = "INSUFFICIENT_BENCHMARK_HISTORY"
                continue
            dates = broad.index[-(window + 1):]
            if dates[-1] not in price.index:
                row[sc] = "STALE_INDEX_PRICE"
                continue
            aligned = price.reindex(dates)
            if aligned.isna().any():
                row[sc] = "MISSING_EXACT_BENCHMARK_SESSION"
                continue
            index_return = (aligned.iloc[-1] / aligned.iloc[0] - 1) * 100
            benchmark_return = (broad.loc[dates[-1]] / broad.loc[dates[0]] - 1) * 100
            row[ic] = index_return
            row[bc] = benchmark_return
            row[rc] = index_return - benchmark_return
            row[sc] = "AVAILABLE"
        rows.append(row)
    result = pd.DataFrame(rows)
    if not result.empty:
        result = result.sort_values("RS_VS_NIFTY500_123D_PP", ascending=False,
                                   na_position="last").reset_index(drop=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--indices", default=str(ROOT / "data/phase1_history/index_history.csv"))
    parser.add_argument("--registry", default=str(ROOT / "data/reference/index_registry.csv"))
    parser.add_argument("--benchmark", default="Nifty 500")
    parser.add_argument("--out", default=str(ROOT / "data/index_rs_vs_nifty500.csv"))
    args = parser.parse_args()
    history = pd.read_csv(args.indices, dtype={"INDEX": str})
    registry = pd.read_csv(args.registry, dtype=str, keep_default_na=False)
    result = calculate_index_rs(history, registry, args.benchmark)
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output, index=False)
    print(f"Catalogue indices: {len(result)}")
    for window in WINDOWS:
        print(f"{window}D RS available: {result[f'RS_VS_NIFTY500_{window}D_PP'].notna().sum()}")
    print(f"Output: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
