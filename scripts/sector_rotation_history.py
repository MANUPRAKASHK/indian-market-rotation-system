#!/usr/bin/env python3
"""Build the additive Stage 3 historical index/sector rotation series.

This module does not modify the existing sector_rotation.csv contract.
Month windows are approximated by completed Nifty 500 trading sessions:
1M=21, 3M=63, 6M=126, and 12M=252.
"""
import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
INPUT = DATA / "index_master.csv"
OUTPUT = DATA / "sector_index_rotation_history.csv"
BENCHMARK = "Nifty 500"
HORIZONS = {"1M": 21, "3M": 63, "6M": 126, "12M": 252}
TREND_LOOKBACK = 21
VERSION = "stage3-index-rs-v1"
NA = "NOT AVAILABLE"


def load_index_history(path=INPUT):
    frame = pd.read_csv(path)
    required = {"DATE", "INDEX", "CATEGORY", "CLOSE"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"index_master missing columns: {sorted(missing)}")
    frame["DATE"] = pd.to_datetime(frame["DATE"], errors="coerce")
    frame["INDEX"] = frame["INDEX"].astype("string").str.strip()
    frame["CATEGORY"] = frame["CATEGORY"].astype("string").str.strip().fillna(NA)
    frame["CLOSE"] = pd.to_numeric(frame["CLOSE"], errors="coerce")
    frame = frame.dropna(subset=["DATE", "INDEX"])
    frame = frame[frame["CLOSE"].gt(0)]
    # Reject conflicting duplicate observations rather than silently choosing one.
    dup = frame.duplicated(["DATE", "INDEX"], keep=False)
    if dup.any():
        conflicts = frame.loc[dup].groupby(["DATE", "INDEX"])["CLOSE"].nunique()
        if conflicts.gt(1).any():
            raise ValueError("Conflicting duplicate DATE/INDEX closes in index_master")
        frame = frame.drop_duplicates(["DATE", "INDEX"])
    return frame.sort_values(["DATE", "INDEX"]).reset_index(drop=True)


def calculate_history(master):
    if master.empty:
        return pd.DataFrame(columns=output_columns())
    duplicate_mask = master.duplicated(["DATE", "INDEX"], keep=False)
    if duplicate_mask.any():
        duplicate_closes = master.loc[duplicate_mask].groupby(["DATE", "INDEX"])["CLOSE"].nunique()
        if duplicate_closes.gt(1).any():
            raise ValueError("Conflicting duplicate DATE/INDEX closes in index history")
        master = master.drop_duplicates(["DATE", "INDEX"])
    pivot = master.pivot(index="DATE", columns="INDEX", values="CLOSE").sort_index()
    if BENCHMARK not in pivot.columns:
        raise ValueError(f"Required benchmark {BENCHMARK!r} is absent")
    # Keep every date represented by the source index file in the session axis.
    # If the benchmark row is missing on one such date, preserve the slot so
    # later H-session shifts do not compress time around that missing session.
    session_dates = pivot.index
    if len(session_dates) == 0:
        return pd.DataFrame(columns=output_columns())
    prices = pivot.reindex(session_dates)
    bench = prices[BENCHMARK]
    names = list(prices.columns)
    categories = (master.sort_values("DATE").drop_duplicates("INDEX", keep="last")
                  .set_index("INDEX")["CATEGORY"].to_dict())

    data = {}
    rs_values = {}
    for label, horizon in HORIZONS.items():
        bench_return = (bench / bench.shift(horizon) - 1) * 100
        index_return = (prices / prices.shift(horizon) - 1) * 100
        rs = index_return.sub(bench_return, axis=0)
        data[f"RETURN_{label}_PCT"] = index_return
        data[f"NIFTY500_RETURN_{label}_PCT"] = pd.DataFrame(
            {name: bench_return for name in names}, index=session_dates
        )
        data[f"RS_{label}_PP"] = rs
        data[f"RS_STATUS_{label}"] = rs.notna().replace({True: "AVAILABLE", False: NA})
        rs_values[label] = rs

    # Improvement is the change in trailing 1M RS over the prior 21 benchmark sessions.
    change = rs_values["1M"] - rs_values["1M"].shift(TREND_LOOKBACK)
    data["RS_1M_CHANGE_1M_PP"] = change
    data["RS_TREND_STATUS"] = change.notna().replace({True: "AVAILABLE", False: NA})
    def direction(value):
        if pd.isna(value):
            return NA
        return "IMPROVING" if value > 0 else "DETERIORATING" if value < 0 else "UNCHANGED"

    data["RS_DIRECTION"] = change.apply(lambda column: column.map(direction))
    previous_rs = rs_values["1M"].shift(1)
    cross = pd.DataFrame(index=session_dates, columns=names, dtype="object")
    for name in names:
        for date in session_dates:
            current_value, previous_value = rs_values["1M"].at[date, name], previous_rs.at[date, name]
            if pd.isna(current_value) or pd.isna(previous_value):
                cross.at[date, name] = NA
            elif current_value > 0 and previous_value <= 0:
                cross.at[date, name] = "CROSSED ABOVE ZERO"
            elif current_value < 0 and previous_value >= 0:
                cross.at[date, name] = "CROSSED BELOW ZERO"
            else:
                cross.at[date, name] = "NO CROSSOVER"
    data["RS_1M_CROSSOVER"] = cross

    phase = pd.DataFrame(index=session_dates, columns=names, dtype="object")
    short, medium = rs_values["1M"], rs_values["3M"]
    for name in names:
        both = short[name].notna() & medium[name].notna()
        on_zero = both & (short[name].eq(0) | medium[name].eq(0))
        phase.loc[on_zero, name] = "NEUTRAL"
        phase.loc[both & ~on_zero & short[name].gt(0) & medium[name].gt(0), name] = "LEADING"
        phase.loc[both & ~on_zero & short[name].gt(0) & medium[name].lt(0), name] = "IMPROVING"
        phase.loc[both & ~on_zero & short[name].lt(0) & medium[name].gt(0), name] = "WEAKENING"
        phase.loc[both & ~on_zero & short[name].lt(0) & medium[name].lt(0), name] = "LAGGING"
    phase = phase.fillna(NA)
    phase[BENCHMARK] = "NOT APPLICABLE"
    data["ROTATION_PHASE"] = phase

    rs_1m = rs_values["1M"]
    ranks = pd.DataFrame(index=session_dates, columns=names, dtype="float64")
    for date in session_dates:
        for category in set(categories.values()):
            members = [name for name in names if name != BENCHMARK and categories.get(name) == category]
            valid = rs_1m.loc[date, members].dropna()
            if not valid.empty:
                ranks.loc[date, valid.index] = valid.rank(ascending=False, method="min")
    data["CATEGORY_RANK_1M"] = ranks

    sector_ranks = pd.DataFrame(index=session_dates, columns=names, dtype="float64")
    sector_names = [name for name in names if categories.get(name) == "Sector"]
    if sector_names:
        for date in session_dates:
            valid = rs_1m.loc[date, sector_names].dropna()
            if not valid.empty:
                sector_ranks.loc[date, valid.index] = valid.rank(ascending=False, method="min")
    data["SECTOR_RANK_1M"] = sector_ranks

    records = []
    for date in session_dates:
        for name in names:
            record = {
                "AS_OF_DATE": date.date().isoformat(),
                "INDEX": name,
                "CATEGORY": categories.get(name, NA),
                "CLOSE": prices.at[date, name],
                "BENCHMARK_STATUS": "AVAILABLE" if pd.notna(bench.at[date]) else NA,
                "ROTATION_PHASE": data["ROTATION_PHASE"].at[date, name],
                "RS_1M_CHANGE_1M_PP": data["RS_1M_CHANGE_1M_PP"].at[date, name],
                "RS_TREND_STATUS": data["RS_TREND_STATUS"].at[date, name],
                "RS_DIRECTION": data["RS_DIRECTION"].at[date, name],
                "RS_1M_CROSSOVER": data["RS_1M_CROSSOVER"].at[date, name],
                "CATEGORY_RANK_1M": data["CATEGORY_RANK_1M"].at[date, name],
                "SECTOR_RANK_1M": data["SECTOR_RANK_1M"].at[date, name],
                "HISTORY_SESSIONS": int((session_dates <= date).sum()),
                "CALCULATION_VERSION": VERSION,
            }
            for label in HORIZONS:
                for prefix in (f"RETURN_{label}_PCT", f"NIFTY500_RETURN_{label}_PCT", f"RS_{label}_PP", f"RS_STATUS_{label}"):
                    record[prefix] = data[prefix].at[date, name]
            records.append(record)
    result = pd.DataFrame(records, columns=output_columns())
    return result.sort_values(["AS_OF_DATE", "CATEGORY", "CATEGORY_RANK_1M", "INDEX"],
                              na_position="last").reset_index(drop=True)


def output_columns():
    columns = ["AS_OF_DATE", "INDEX", "CATEGORY", "CLOSE", "BENCHMARK_STATUS"]
    for label in HORIZONS:
        columns.extend([f"RETURN_{label}_PCT", f"NIFTY500_RETURN_{label}_PCT",
                        f"RS_{label}_PP", f"RS_STATUS_{label}"])
    columns.extend(["RS_1M_CHANGE_1M_PP", "RS_TREND_STATUS", "RS_DIRECTION", "RS_1M_CROSSOVER",
                    "ROTATION_PHASE", "CATEGORY_RANK_1M", "SECTOR_RANK_1M",
                    "HISTORY_SESSIONS", "CALCULATION_VERSION"])
    return columns


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(INPUT))
    parser.add_argument("--out", default=str(OUTPUT))
    args = parser.parse_args()
    result = calculate_history(load_index_history(args.input))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.out, index=False)
    print(f"Historical index rotation rows: {len(result)}; output: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
