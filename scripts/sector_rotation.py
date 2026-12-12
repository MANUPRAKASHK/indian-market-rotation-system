#!/usr/bin/env python3
"""Index-level sector rotation engine (V1).

Reads data/index_master.csv and produces:
  data/sector_rotation.csv
  data/sector_rotation.xlsx

The engine uses observed trading dates, not calendar days. Missing history is
kept unavailable; it is never converted to zero or treated as weakness.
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
MASTER = DATA / "index_master.csv"
CSV_OUT = DATA / "sector_rotation.csv"
XLSX_OUT = DATA / "sector_rotation.xlsx"
BENCHMARK = "Nifty 500"
WINDOWS = (5, 20, 60)
SCORE_WEIGHTS = {5: 0.30, 20: 0.50, 60: 0.20}
NA = "NOT AVAILABLE"


def load_master(path=MASTER):
    if not Path(path).exists():
        raise FileNotFoundError(f"Index master not found: {path}")
    df = pd.read_csv(path)
    required = {"DATE", "INDEX", "CATEGORY", "CLOSE"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"index_master missing columns: {sorted(missing)}")
    df["DATE"] = pd.to_datetime(df["DATE"], errors="coerce")
    df["CLOSE"] = pd.to_numeric(df["CLOSE"], errors="coerce")
    df["INDEX"] = df["INDEX"].astype(str).str.strip()
    df["CATEGORY"] = df["CATEGORY"].astype(str).str.strip()
    df = df.dropna(subset=["DATE", "CLOSE"])
    df = df[df["CLOSE"] > 0]
    df = df.drop_duplicates(["DATE", "INDEX"], keep="last")
    return df.sort_values(["DATE", "INDEX"]).reset_index(drop=True)


def calculate_rotation(master):
    """Calculate the latest available snapshot for all captured indices."""
    if master.empty:
        raise ValueError("Index master contains no valid observations.")
    dates = sorted(master["DATE"].dropna().unique())
    latest = dates[-1]
    pivot = master.pivot_table(index="DATE", columns="INDEX", values="CLOSE", aggfunc="last").reindex(dates)
    if BENCHMARK not in pivot.columns:
        raise ValueError(f"Required benchmark '{BENCHMARK}' is absent from index_master.")

    bench = pivot[BENCHMARK]
    rows = master[master["DATE"] == latest][["INDEX", "CATEGORY", "CLOSE"]].copy()
    rows = rows.drop_duplicates("INDEX").set_index("INDEX")
    rows["AS_OF_DATE"] = pd.Timestamp(latest).date().isoformat()
    rows["HISTORY_DAYS"] = len(dates)

    for window in WINDOWS:
        period_return = pivot.pct_change(periods=window, fill_method=None).loc[latest] * 100
        rows[f"RETURN_{window}D_PCT"] = period_return.reindex(rows.index)
        bench_return = period_return.get(BENCHMARK)
        if pd.notna(bench_return):
            rows[f"RS_{window}D_PP"] = rows[f"RETURN_{window}D_PCT"] - bench_return
        else:
            rows[f"RS_{window}D_PP"] = pd.NA

    # Moving averages are based only on captured daily closes.
    for window in (20, 50, 200):
        ma = pivot.rolling(window=window, min_periods=window).mean().loc[latest]
        rows[f"SMA_{window}D"] = ma.reindex(rows.index)
        rows[f"CLOSE_VS_SMA_{window}D_PCT"] = (
            (rows["CLOSE"] / rows[f"SMA_{window}D"] - 1) * 100
        )

    def quadrant(r):
        short, medium = r.get("RS_5D_PP"), r.get("RS_20D_PP")
        if pd.isna(short) or pd.isna(medium):
            return NA
        if short > 0 and medium > 0:
            return "LEADING"
        if short > 0 and medium <= 0:
            return "IMPROVING"
        if short <= 0 and medium > 0:
            return "WEAKENING"
        return "LAGGING"

    rows["ROTATION_PHASE"] = rows.apply(quadrant, axis=1)

    # Calculate percentile scores separately inside each index category.
    # This keeps Broad, Market-cap, Sector and Thematic comparisons independent.
    rows["ROTATION_SCORE"] = pd.NA
    rows["SCORE_COVERAGE_PCT"] = pd.NA
    rows["SCORE_STATUS"] = "NOT APPLICABLE"
    rows["CATEGORY_RANK"] = pd.NA
    for category in rows["CATEGORY"].dropna().unique():
        family = rows[rows["CATEGORY"].eq(category)].copy()
        percentiles = {}
        for window in WINDOWS:
            col = f"RS_{window}D_PP"
            values = family[col]
            percentiles[window] = values.rank(pct=True, method="average") * 100 if values.notna().any() else pd.Series(index=family.index, dtype="float64")
        for idx, row in family.iterrows():
            available = [w for w in WINDOWS if pd.notna(row.get(f"RS_{w}D_PP"))]
            rows.loc[idx, "SCORE_COVERAGE_PCT"] = round(sum(SCORE_WEIGHTS[w] for w in available) * 100, 1)
            if 5 not in available or 20 not in available:
                rows.loc[idx, "SCORE_STATUS"] = "NOT AVAILABLE"
                continue
            weight_sum = sum(SCORE_WEIGHTS[w] for w in available)
            score = sum(SCORE_WEIGHTS[w] * percentiles[w].get(idx, 0) for w in available) / weight_sum
            rows.loc[idx, "ROTATION_SCORE"] = round(float(score), 2)
            rows.loc[idx, "SCORE_STATUS"] = "ACTIVE" if 60 in available else "PROVISIONAL"
        ranked = rows.loc[family.index, "ROTATION_SCORE"].dropna().rank(ascending=False, method="min")
        rows.loc[ranked.index, "CATEGORY_RANK"] = ranked

    sector_mask = rows["CATEGORY"].eq("Sector")
    rows["SECTOR_RANK"] = pd.NA
    sector_ranked = rows.loc[sector_mask, "ROTATION_SCORE"].dropna().rank(ascending=False, method="min")
    rows.loc[sector_ranked.index, "SECTOR_RANK"] = sector_ranked

    rows["TREND_STATUS"] = NA
    has_sma20 = rows["SMA_20D"].notna()
    rows.loc[has_sma20 & (rows["CLOSE"] > rows["SMA_20D"]), "TREND_STATUS"] = "ABOVE 20D SMA"
    rows.loc[has_sma20 & (rows["CLOSE"] <= rows["SMA_20D"]), "TREND_STATUS"] = "BELOW 20D SMA"

    # Rank only sector indices; other families remain visible for context.
    rows["SECTOR_RANK"] = pd.NA
    ranked = rows.loc[sector_mask, "ROTATION_SCORE"].dropna().rank(ascending=False, method="min")
    rows.loc[ranked.index, "SECTOR_RANK"] = ranked

    rows = rows.reset_index().rename(columns={"index": "INDEX"})
    ordered = [
        "AS_OF_DATE", "INDEX", "CATEGORY", "CLOSE", "RETURN_5D_PCT", "RS_5D_PP",
        "RETURN_20D_PCT", "RS_20D_PP", "RETURN_60D_PCT", "RS_60D_PP",
        "ROTATION_PHASE", "ROTATION_SCORE", "CATEGORY_RANK", "SECTOR_RANK", "SCORE_COVERAGE_PCT",
        "SCORE_STATUS", "SMA_20D", "CLOSE_VS_SMA_20D_PCT", "SMA_50D",
        "CLOSE_VS_SMA_50D_PCT", "SMA_200D", "CLOSE_VS_SMA_200D_PCT",
        "TREND_STATUS", "HISTORY_DAYS",
    ]
    return rows[[c for c in ordered if c in rows.columns]].sort_values(
        ["CATEGORY", "SECTOR_RANK", "INDEX"], na_position="last"
    ).reset_index(drop=True)


def market_regime(rotation):
    row = rotation[rotation["INDEX"] == BENCHMARK]
    if row.empty:
        return pd.DataFrame([{"AS_OF_DATE": "", "MARKET_REGIME": NA, "REASON": "Benchmark unavailable"}])
    r = row.iloc[0]
    ret20 = r.get("RETURN_20D_PCT")
    trend = r.get("TREND_STATUS")
    if pd.isna(ret20) or trend == NA:
        regime, reason = NA, "Insufficient history for 20-day return and moving average"
    elif ret20 > 0 and trend == "ABOVE 20D SMA":
        regime, reason = "SUPPORTIVE", "Nifty 500 positive over 20 sessions and above its 20D SMA"
    elif ret20 < 0 and trend == "BELOW 20D SMA":
        regime, reason = "WEAK", "Nifty 500 negative over 20 sessions and below its 20D SMA"
    else:
        regime, reason = "MIXED / RANGE-BOUND", "20-day return and 20D trend do not confirm the same direction"
    return pd.DataFrame([{
        "AS_OF_DATE": r["AS_OF_DATE"], "MARKET_REGIME": regime,
        "NIFTY_500_RETURN_20D_PCT": ret20, "NIFTY_500_TREND": trend, "REASON": reason,
    }])


def data_status(master, rotation):
    dates = sorted(master["DATE"].dt.strftime("%Y-%m-%d").unique())
    n = len(dates)
    rows = [
        ("Latest date", dates[-1] if dates else NA),
        ("Available trading sessions", n),
        ("5-day return", "ACTIVE" if n >= 6 else f"NOT AVAILABLE ({n}/6 sessions)"),
        ("20-day return / SMA20", "ACTIVE" if n >= 21 else f"NOT AVAILABLE ({n}/21 sessions)"),
        ("60-day return", "ACTIVE" if n >= 61 else f"NOT AVAILABLE ({n}/61 sessions)"),
        ("SMA50", "ACTIVE" if n >= 50 else f"NOT AVAILABLE ({n}/50 sessions)"),
        ("SMA200", "ACTIVE" if n >= 200 else f"NOT AVAILABLE ({n}/200 sessions)"),
        ("Sector breadth", "NOT AVAILABLE - constituent-to-sector mapping not yet integrated"),
        ("Fundamentals", "NOT AVAILABLE - fundamentals module not yet integrated"),
        ("Score note", "Sector score is cross-sectional and provisional until 60D data is available."),
    ]
    return pd.DataFrame(rows, columns=["DATA_ITEM", "STATUS"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(MASTER))
    parser.add_argument("--out-csv", default=str(CSV_OUT))
    parser.add_argument("--out-xlsx", default=str(XLSX_OUT))
    args = parser.parse_args()

    master = load_master(args.input)
    rotation = calculate_rotation(master)
    regime = market_regime(rotation)
    status = data_status(master, rotation)

    Path(args.out_csv).parent.mkdir(parents=True, exist_ok=True)
    write_csv_atomic(rotation, args.out_csv, required_columns=rotation.columns,
                     key_columns=["AS_OF_DATE", "INDEX"])
    with pd.ExcelWriter(args.out_xlsx, engine="openpyxl") as writer:
        rotation.to_excel(writer, sheet_name="All_Indices", index=False)
        rotation[rotation["CATEGORY"] == "Sector"].to_excel(writer, sheet_name="Sector_Rotation", index=False)
        rotation[rotation["CATEGORY"] == "Thematic"].to_excel(writer, sheet_name="Thematic_Rotation", index=False)
        rotation[rotation["CATEGORY"].isin(["Broad", "Market-cap"])].to_excel(writer, sheet_name="Market_Context", index=False)
        regime.to_excel(writer, sheet_name="Market_Regime", index=False)
        status.to_excel(writer, sheet_name="Data_Status", index=False)
    print(f"Latest date: {rotation['AS_OF_DATE'].iloc[0]}")
    print(f"Sector rows: {(rotation['CATEGORY'] == 'Sector').sum()}")
    print(f"Rotation CSV: {args.out_csv}")
    print(f"Rotation workbook: {args.out_xlsx}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
