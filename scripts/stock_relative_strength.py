#!/usr/bin/env python3
"""Rank index constituents by performance relative to their own index.

Input mapping (maintained from dated official constituent CSVs):
config/index_constituents.csv columns:
INDEX,SYMBOL,AS_OF_DATE,WEIGHT_PCT,SOURCE_URL

Weights are displayed for context only; ranking/classification never uses weight.
Missing constituent mappings or insufficient history remain explicitly unavailable.
"""
import argparse
from pathlib import Path
import pandas as pd

try:
    from .output_safety import write_csv_atomic
except ImportError:
    from output_safety import write_csv_atomic

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
BHAV = DATA / "bhav_master.csv"
INDEX_MASTER = DATA / "index_master.csv"
MAPPING = ROOT / "config" / "index_constituents.csv"
OUT = DATA / "stock_relative_strength.csv"
WINDOWS = (5, 20, 60)
NA = "NOT AVAILABLE"


def _clean_symbols(s):
    return s.astype(str).str.strip().str.upper()


def load_inputs(mapping_path=MAPPING, bhav_path=BHAV, index_path=INDEX_MASTER):
    for p in (mapping_path, bhav_path, index_path):
        if not Path(p).exists():
            raise FileNotFoundError(f"Required input missing: {p}")
    members = pd.read_csv(mapping_path)
    required = {"INDEX", "SYMBOL", "AS_OF_DATE", "WEIGHT_PCT", "SOURCE_URL"}
    if required - set(members.columns):
        raise ValueError(f"Constituent mapping needs columns: {sorted(required)}")
    members["INDEX"] = members["INDEX"].astype(str).str.strip()
    members["SYMBOL"] = _clean_symbols(members["SYMBOL"])
    members["AS_OF_DATE"] = pd.to_datetime(members["AS_OF_DATE"], errors="coerce")
    members["WEIGHT_PCT"] = pd.to_numeric(members["WEIGHT_PCT"], errors="coerce")
    members = members.dropna(subset=["AS_OF_DATE"])
    # Use only the latest complete snapshot per index; don't leave removed names
    # in the current list just because they appeared in an older snapshot.
    latest_snapshot = members.groupby("INDEX")["AS_OF_DATE"].transform("max")
    members = members[members["AS_OF_DATE"].eq(latest_snapshot)]
    members = members.drop_duplicates(["INDEX", "SYMBOL"], keep="last")

    stocks = pd.read_csv(bhav_path)
    stocks["DATE"] = pd.to_datetime(stocks["DATE"], errors="coerce")
    stocks["SYMBOL"] = _clean_symbols(stocks["SYMBOL"])
    stocks["SERIES"] = stocks["SERIES"].astype(str).str.strip()
    stocks["CLOSE"] = pd.to_numeric(stocks["CLOSE"], errors="coerce")
    stocks = stocks[(stocks["SERIES"] == "EQ") & stocks["CLOSE"].gt(0)].dropna(subset=["DATE"])
    stocks = stocks.drop_duplicates(["DATE", "SYMBOL"], keep="last")

    indices = pd.read_csv(index_path)
    indices["DATE"] = pd.to_datetime(indices["DATE"], errors="coerce")
    indices["INDEX"] = indices["INDEX"].astype(str).str.strip()
    indices["CLOSE"] = pd.to_numeric(indices["CLOSE"], errors="coerce")
    indices = indices.dropna(subset=["DATE"])
    indices = indices[indices["CLOSE"].gt(0)].drop_duplicates(["DATE", "INDEX"], keep="last")
    return members, stocks, indices


def classify(rs5, rs20):
    if pd.isna(rs5) or pd.isna(rs20):
        return NA
    if rs5 > 0 and rs20 > 0:
        return "LEADING"
    if rs5 > 0 and rs20 <= 0:
        return "IMPROVING"
    if rs5 <= 0 and rs20 > 0:
        return "WEAKENING"
    return "LAGGING"


def calculate(members, stocks, indices):
    stock_px = stocks.pivot(index="DATE", columns="SYMBOL", values="CLOSE").sort_index()
    index_px = indices.pivot(index="DATE", columns="INDEX", values="CLOSE").sort_index()
    rows = []
    for (index_name, symbol), member in members.groupby(["INDEX", "SYMBOL"], sort=True):
        if index_name not in index_px.columns or symbol not in stock_px.columns:
            rows.append({
                "INDEX": index_name, "SYMBOL": symbol,
                "MEMBERSHIP_AS_OF": member["AS_OF_DATE"].max().date().isoformat(),
                "WEIGHT_PCT": member["WEIGHT_PCT"].iloc[-1],
                "SOURCE_URL": member["SOURCE_URL"].iloc[-1],
                "DATA_STATUS": "MISSING STOCK OR INDEX PRICE SERIES",
            })
            continue
        # Align on actual dates where both stock and its own index have observations.
        aligned = pd.concat([stock_px[symbol].rename("STOCK"), index_px[index_name].rename("INDEX")], axis=1).dropna()
        if aligned.empty:
            continue
        latest_date = aligned.index.max()
        row = {
            "AS_OF_DATE": latest_date.date().isoformat(),
            "INDEX": index_name,
            "SYMBOL": symbol,
            "MEMBERSHIP_AS_OF": member["AS_OF_DATE"].max().date().isoformat(),
            "WEIGHT_PCT": member["WEIGHT_PCT"].iloc[-1],
            "SOURCE_URL": member["SOURCE_URL"].iloc[-1],
            "STOCK_CLOSE": aligned.loc[latest_date, "STOCK"],
            "INDEX_CLOSE": aligned.loc[latest_date, "INDEX"],
            "DATA_STATUS": "ACTIVE",
        }
        for w in WINDOWS:
            if len(aligned) > w:
                base = aligned.iloc[-(w + 1)]
                stock_ret = (aligned.loc[latest_date, "STOCK"] / base["STOCK"] - 1) * 100
                index_ret = (aligned.loc[latest_date, "INDEX"] / base["INDEX"] - 1) * 100
                row[f"STOCK_RETURN_{w}D_PCT"] = stock_ret
                row[f"INDEX_RETURN_{w}D_PCT"] = index_ret
                row[f"RS_VS_OWN_INDEX_{w}D_PP"] = stock_ret - index_ret
            else:
                row[f"STOCK_RETURN_{w}D_PCT"] = pd.NA
                row[f"INDEX_RETURN_{w}D_PCT"] = pd.NA
                row[f"RS_VS_OWN_INDEX_{w}D_PP"] = pd.NA
        row["RS_PHASE"] = classify(row.get("RS_VS_OWN_INDEX_5D_PP"), row.get("RS_VS_OWN_INDEX_20D_PP"))
        row["RS_ACCELERATION_5D_MINUS_20D_PP"] = (
            row["RS_VS_OWN_INDEX_5D_PP"] - row["RS_VS_OWN_INDEX_20D_PP"]
            if pd.notna(row["RS_VS_OWN_INDEX_5D_PP"]) and pd.notna(row["RS_VS_OWN_INDEX_20D_PP"])
            else pd.NA
        )
        rows.append(row)
    columns = [
        "AS_OF_DATE", "INDEX", "SYMBOL", "MEMBERSHIP_AS_OF", "WEIGHT_PCT", "SOURCE_URL",
        "STOCK_CLOSE", "INDEX_CLOSE",
        "STOCK_RETURN_5D_PCT", "INDEX_RETURN_5D_PCT", "RS_VS_OWN_INDEX_5D_PP",
        "STOCK_RETURN_20D_PCT", "INDEX_RETURN_20D_PCT", "RS_VS_OWN_INDEX_20D_PP",
        "STOCK_RETURN_60D_PCT", "INDEX_RETURN_60D_PCT", "RS_VS_OWN_INDEX_60D_PP",
        "RS_PHASE", "RS_ACCELERATION_5D_MINUS_20D_PP", "DATA_STATUS",
    ]
    out = pd.DataFrame(rows)
    if out.empty:
        return pd.DataFrame(columns=columns)
    return out.sort_values(
        ["INDEX", "RS_VS_OWN_INDEX_20D_PP", "RS_VS_OWN_INDEX_5D_PP"],
        ascending=[True, False, False], na_position="last"
    ).reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mapping", default=str(MAPPING))
    ap.add_argument("--bhav", default=str(BHAV))
    ap.add_argument("--indices", default=str(INDEX_MASTER))
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    members, stocks, indices = load_inputs(args.mapping, args.bhav, args.indices)
    result = calculate(members, stocks, indices)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    write_csv_atomic(result, args.out, required_columns=result.columns,
                     key_columns=["INDEX", "SYMBOL"])
    print(f"Constituent RS rows: {len(result)}")
    print(f"Output: {args.out}")
    if result.empty:
        print("No constituent data available; preserving the previous output.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
