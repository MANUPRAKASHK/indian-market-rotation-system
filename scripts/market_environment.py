#!/usr/bin/env python3
"""Build a transparent daily market regime series from completed index closes."""
import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
INPUT = DATA / "index_master.csv"
BREADTH = DATA / "sector_participation_history.csv"
OUTPUT = DATA / "market_environment_history.csv"
NA = "NOT AVAILABLE"


def calculate_environment(index_history, breadth=None):
    required = {"DATE", "INDEX", "CLOSE"}
    if not required.issubset(index_history.columns):
        raise ValueError(f"index history missing columns: {sorted(required - set(index_history.columns))}")
    data = index_history.copy()
    data["DATE"] = pd.to_datetime(data["DATE"], errors="coerce")
    data["CLOSE"] = pd.to_numeric(data["CLOSE"], errors="coerce")
    data["INDEX"] = data["INDEX"].astype(str).str.strip()
    data = data.dropna(subset=["DATE", "CLOSE"])
    data = data[data["CLOSE"].gt(0)]
    if data.duplicated(["DATE", "INDEX"], keep=False).any():
        raise ValueError("Duplicate DATE/INDEX market environment observations")
    pivot = data.pivot(index="DATE", columns="INDEX", values="CLOSE").sort_index()
    if "Nifty 500" not in pivot:
        raise ValueError("Nifty 500 benchmark is required")
    benchmark = pivot["Nifty 500"]
    rows = []
    broad = breadth.copy() if breadth is not None else pd.DataFrame()
    if not broad.empty:
        broad["AS_OF_DATE"] = broad["AS_OF_DATE"].astype(str)
        broad = broad[(broad["INDEX"].eq("Nifty 500"))]
    for date in pivot.index:
        close = benchmark.loc[date]
        ret21 = close / benchmark.shift(21).loc[date] - 1 if pd.notna(benchmark.shift(21).loc[date]) else pd.NA
        ret63 = close / benchmark.shift(63).loc[date] - 1 if pd.notna(benchmark.shift(63).loc[date]) else pd.NA
        sma50 = benchmark.loc[:date].tail(50).mean() if benchmark.loc[:date].tail(50).size == 50 else pd.NA
        sma200 = benchmark.loc[:date].tail(200).mean() if benchmark.loc[:date].tail(200).size == 200 else pd.NA
        rs21, rs63 = [], []
        for name in ("Nifty 50", "NIFTY MIDCAP 150", "NIFTY SMLCAP 250"):
            if name not in pivot:
                continue
            series = pivot[name]
            if pd.notna(series.loc[date]) and pd.notna(series.shift(21).loc[date]) and pd.notna(benchmark.shift(21).loc[date]):
                rs21.append(((series.loc[date] / series.shift(21).loc[date] - 1) - ret21) * 100)
            if pd.notna(series.loc[date]) and pd.notna(series.shift(63).loc[date]) and pd.notna(benchmark.shift(63).loc[date]):
                rs63.append(((series.loc[date] / series.shift(63).loc[date] - 1) - ret63) * 100)
        bday = date.date().isoformat()
        b = broad[broad["AS_OF_DATE"].eq(bday)] if not broad.empty else pd.DataFrame()
        breadth_value = pd.to_numeric(b.get("ABOVE_50DMA_PCT", pd.Series(index=b.index, dtype=float)), errors="coerce")
        eligible = pd.to_numeric(b.get("ELIGIBLE_50DMA_COUNT", pd.Series(index=b.index, dtype=float)), errors="coerce")
        verified = pd.to_numeric(b.get("VERIFIED_CONSTITUENT_COUNT", pd.Series(index=b.index, dtype=float)), errors="coerce")
        statuses = b.get("BREADTH_50DMA_STATUS", pd.Series(index=b.index, dtype=str))
        breadth_complete = (not b.empty and statuses.eq("AVAILABLE").all() and breadth_value.notna().all() and
                            eligible.notna().all() and verified.notna().all() and (eligible == verified).all() and eligible.sum() > 0)
        breadth_status = "AVAILABLE" if breadth_complete else NA
        breadth_pct = float((breadth_value * eligible).sum() / eligible.sum()) if breadth_complete else pd.NA
        # Core regime requires both 1M and 3M broad-market returns and a 50D trend.
        available = pd.notna(ret21) and pd.notna(ret63) and pd.notna(sma50)
        signals = []
        if available:
            signals.extend([int(ret21 > 0), int(ret63 > 0), int(close > sma50)])
            if pd.notna(sma200):
                signals.append(int(close > sma200))
            if rs21:
                signals.append(int(sum(rs21) / len(rs21) > 0))
            if rs63:
                signals.append(int(sum(rs63) / len(rs63) > 0))
            if breadth_status == "AVAILABLE":
                signals.append(1 if breadth_pct >= 60 else -1 if breadth_pct <= 40 else 0)
            score = sum(1 if value > 0 else -1 for value in signals)
            n = len(signals)
            if score >= max(4, n - 2):
                regime = "STRONG"
            elif score >= 2:
                regime = "SUPPORTIVE"
            elif score <= -max(4, n - 2):
                regime = "VERY WEAK"
            elif score <= -2:
                regime = "WEAK"
            else:
                regime = "NEUTRAL"
        else:
            score, n, regime = pd.NA, 0, "NOT AVAILABLE"
        rows.append({"AS_OF_DATE": bday, "NIFTY500_CLOSE": close,
                     "NIFTY500_RETURN_21S_PCT": ret21 * 100 if pd.notna(ret21) else pd.NA,
                     "NIFTY500_RETURN_63S_PCT": ret63 * 100 if pd.notna(ret63) else pd.NA,
                     "NIFTY500_SMA_50": sma50, "NIFTY500_SMA_200": sma200,
                     "NIFTY500_ABOVE_SMA_50": close > sma50 if pd.notna(sma50) else pd.NA,
                     "NIFTY500_ABOVE_SMA_200": close > sma200 if pd.notna(sma200) else pd.NA,
                     "AVG_BROAD_RS_21S_PP": sum(rs21) / len(rs21) if rs21 else pd.NA,
                     "AVG_BROAD_RS_63S_PP": sum(rs63) / len(rs63) if rs63 else pd.NA,
                     "NIFTY500_ABOVE_50DMA_BREADTH_PCT": breadth_pct,
                     "BREADTH_STATUS": breadth_status, "REGIME_SCORE": score,
                     "REGIME_SIGNAL_COUNT": n, "MARKET_ENVIRONMENT": regime,
                     "DATA_STATUS": "AVAILABLE" if available else "INSUFFICIENT HISTORY",
                     "METHODOLOGY_VERSION": "market-environment-v1"})
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--indices", default=str(INPUT)); ap.add_argument("--breadth", default=str(BREADTH))
    ap.add_argument("--out", default=str(OUTPUT)); args = ap.parse_args()
    index_history = pd.read_csv(args.indices)
    breadth = pd.read_csv(args.breadth) if Path(args.breadth).exists() else None
    result = calculate_environment(index_history, breadth)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True); result.to_csv(args.out, index=False)
    print(f"Market environment rows: {len(result)}; output: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
