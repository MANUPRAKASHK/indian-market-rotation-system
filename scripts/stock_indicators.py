#!/usr/bin/env python3
"""Build latest technical indicators for every NSE EQ stock in bhav_master.csv.

Uses observed stock trading sessions per symbol. No prices or missing history are
filled. Returns are close-to-close and are not corporate-action adjusted.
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
INPUT = DATA / "bhav_master.csv"
OUTPUT = DATA / "stock_indicators.csv"
RETURN_WINDOWS = (5, 20, 50, 60, 100, 200)
SMA_WINDOWS = (20, 50, 200)


def load_prices(path=INPUT):
    if not Path(path).exists():
        raise FileNotFoundError(f"Stock history not found: {path}")
    df = pd.read_csv(path)
    required = {"DATE", "SYMBOL", "SERIES", "CLOSE", "VOLUME"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"bhav master missing columns: {sorted(missing)}")
    df["DATE"] = pd.to_datetime(df["DATE"], errors="coerce")
    df["SYMBOL"] = df["SYMBOL"].astype(str).str.strip().str.upper()
    df["SERIES"] = df["SERIES"].astype(str).str.strip().str.upper()
    for col in ("CLOSE", "VOLUME", "OPEN", "HIGH", "LOW"):
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df[(df["SERIES"] == "EQ") & df["CLOSE"].gt(0)].dropna(subset=["DATE"])
    return df.drop_duplicates(["DATE", "SYMBOL"], keep="last").sort_values(["SYMBOL", "DATE"])


def calculate(prices):
    rows = []
    for symbol, group in prices.groupby("SYMBOL", sort=True):
        g = group.sort_values("DATE").reset_index(drop=True)
        if g.empty:
            continue
        last = g.iloc[-1]
        row = {
            "AS_OF_DATE": last["DATE"].date().isoformat(),
            "SYMBOL": symbol,
            "CLOSE": last["CLOSE"],
            "VOLUME": last["VOLUME"],
            "HISTORY_SESSIONS": len(g),
            "DATA_STATUS": "ACTIVE",
        }
        for w in RETURN_WINDOWS:
            row[f"RETURN_{w}D_PCT"] = (
                (last["CLOSE"] / g.iloc[-(w + 1)]["CLOSE"] - 1) * 100
                if len(g) > w else pd.NA
            )
        for w in SMA_WINDOWS:
            row[f"SMA_{w}"] = g["CLOSE"].tail(w).mean() if len(g) >= w else pd.NA
            sma = row[f"SMA_{w}"]
            row[f"CLOSE_VS_SMA_{w}_PCT"] = (last["CLOSE"] / sma - 1) * 100 if pd.notna(sma) and sma else pd.NA
        vol20 = g["VOLUME"].tail(20).mean() if len(g) >= 20 else pd.NA
        row["AVG_VOLUME_20D"] = vol20
        row["VOLUME_VS_AVG20_PCT"] = (last["VOLUME"] / vol20 - 1) * 100 if pd.notna(vol20) and vol20 else pd.NA
        if len(g) >= 2 and pd.notna(g.iloc[-2]["CLOSE"]) and g.iloc[-2]["CLOSE"] > 0:
            row["CHANGE_1D_PCT"] = (last["CLOSE"] / g.iloc[-2]["CLOSE"] - 1) * 100
        else:
            row["CHANGE_1D_PCT"] = pd.NA
        rows.append(row)
    columns = ["AS_OF_DATE", "SYMBOL", "CLOSE", "CHANGE_1D_PCT", "VOLUME",
               "AVG_VOLUME_20D", "VOLUME_VS_AVG20_PCT", "HISTORY_SESSIONS",
               *[f"RETURN_{w}D_PCT" for w in RETURN_WINDOWS],
               *[c for w in SMA_WINDOWS for c in (f"SMA_{w}", f"CLOSE_VS_SMA_{w}_PCT")],
               "DATA_STATUS"]
    out = pd.DataFrame(rows, columns=columns)
    if not out.empty:
        out = out.sort_values(["AS_OF_DATE", "SYMBOL"]).reset_index(drop=True)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(INPUT))
    parser.add_argument("--out", default=str(OUTPUT))
    args = parser.parse_args()
    result = calculate(load_prices(args.input))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    write_csv_atomic(result, args.out, required_columns=result.columns,
                     key_columns=["AS_OF_DATE", "SYMBOL"])
    print(f"Stock indicator rows: {len(result)}")
    print(f"Output: {args.out}")
    print("Return windows use each stock's observed trading sessions; insufficient history is NOT AVAILABLE.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
