#!/usr/bin/env python3
"""Audit Phase 2 daily/weekly history coverage and identity quality.

The audit never fills missing sessions, infers ISINs, or merges securities by
symbol. It reports exact symbol+series histories and separately groups rows
with a source ISIN. All dates are measured against sessions actually present
in the supplied archive, not guessed weekday calendars.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import pandas as pd

DAILY_REQUIRED = {"DATE", "SYMBOL", "SERIES", "ISIN", "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"}
WEEKLY_REQUIRED = {"WEEK_END", "SYMBOL", "SERIES", "ISIN", "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"}


def _load(path: str | Path, required: set[str], date_col: str) -> pd.DataFrame:
    frame = pd.read_csv(path, compression="infer", dtype={"ISIN": "string", "SYMBOL": "string", "SERIES": "string"})
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{path} missing required columns: {sorted(missing)}")
    frame = frame.copy()
    frame[date_col] = pd.to_datetime(frame[date_col], errors="coerce")
    if frame[date_col].isna().any():
        raise ValueError(f"{path} contains invalid {date_col} values")
    for col in ("SYMBOL", "SERIES", "ISIN"):
        frame[col] = frame[col].fillna("").astype(str).str.strip().str.upper()
    for col in ("OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    return frame


def audit_history(daily: pd.DataFrame, weekly: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    missing = DAILY_REQUIRED - set(daily.columns)
    if missing:
        raise ValueError(f"Daily data missing columns: {sorted(missing)}")
    missing = WEEKLY_REQUIRED - set(weekly.columns)
    if missing:
        raise ValueError(f"Weekly data missing columns: {sorted(missing)}")

    d = daily.copy()
    w = weekly.copy()
    d["DATE"] = pd.to_datetime(d["DATE"], errors="coerce")
    w["WEEK_END"] = pd.to_datetime(w["WEEK_END"], errors="coerce")
    if d["DATE"].isna().any() or w["WEEK_END"].isna().any():
        raise ValueError("Invalid daily or weekly date")
    for frame in (d, w):
        for col in ("SYMBOL", "SERIES", "ISIN"):
            frame[col] = frame[col].fillna("").astype(str).str.strip().str.upper()
        for col in ("OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"):
            frame[col] = pd.to_numeric(frame[col], errors="coerce")

    duplicate_mask = d.duplicated(["DATE", "SYMBOL", "SERIES"], keep=False)
    invalid_ohlc = (
        d[["OPEN", "HIGH", "LOW", "CLOSE"]].isna().any(axis=1)
        | (d["CLOSE"] <= 0)
        | (d["HIGH"] < d[["OPEN", "CLOSE", "LOW"]].max(axis=1))
        | (d["LOW"] > d[["OPEN", "CLOSE", "HIGH"]].min(axis=1))
        | (d["VOLUME"].notna() & (d["VOLUME"] < 0))
    )
    sessions = sorted(d["DATE"].drop_duplicates())
    session_count = len(sessions)
    rows = []
    for (symbol, series), g in d.groupby(["SYMBOL", "SERIES"], dropna=False, sort=True):
        unique_isins = sorted(x for x in g["ISIN"].unique() if x)
        first, last = g["DATE"].min(), g["DATE"].max()
        expected = sum(first <= session <= last for session in sessions)
        observed = g["DATE"].nunique()
        rows.append({
            "SYMBOL": symbol, "SERIES": series,
            "FIRST_DATE": first.date().isoformat(), "LAST_DATE": last.date().isoformat(),
            "OBSERVED_SESSIONS": observed, "ARCHIVE_SESSIONS_IN_SPAN": expected,
            "ABSENT_ARCHIVE_SESSIONS": max(0, expected - observed),
            "OBSERVATION_COVERAGE_PCT": round(observed / expected * 100, 2) if expected else 0.0,
            "ROW_COUNT": len(g), "UNIQUE_ISIN_COUNT": len(unique_isins),
            "ISIN_VALUES": "|".join(unique_isins),
            "BLANK_ISIN_ROWS": int(g["ISIN"].eq("").sum()),
            "HAS_BLANK_ISIN": bool(g["ISIN"].eq("").any()),
            "DUPLICATE_KEY_ROWS": int(duplicate_mask.loc[g.index].sum()),
            "INVALID_OHLCV_ROWS": int(invalid_ohlc.loc[g.index].sum()),
            "IDENTITY_STATUS": "MULTIPLE_ISINS_REVIEW" if len(unique_isins) > 1 else
                               "MIXED_IDENTIFIED_AND_BLANK_REVIEW" if unique_isins and g["ISIN"].eq("").any() else
                               "MISSING_ISIN_REVIEW" if not unique_isins else "SINGLE_ISIN",
        })
    security = pd.DataFrame(rows)

    isin_rows = []
    identified = d[d["ISIN"].ne("")]
    for isin, g in identified.groupby("ISIN", sort=True):
        symbols = sorted(x for x in g["SYMBOL"].unique() if x)
        series_values = sorted(x for x in g["SERIES"].unique() if x)
        isin_rows.append({
            "ISIN": isin, "SYMBOLS": "|".join(symbols), "SERIES": "|".join(series_values),
            "FIRST_DATE": g["DATE"].min().date().isoformat(),
            "LAST_DATE": g["DATE"].max().date().isoformat(),
            "ROW_COUNT": len(g), "UNIQUE_SYMBOL_COUNT": len(symbols),
            "IDENTITY_STATUS": "MULTIPLE_SYMBOLS_REVIEW" if len(symbols) > 1 else "SINGLE_SYMBOL",
        })
    by_isin = pd.DataFrame(isin_rows)

    transition_rows = []
    for (symbol, series), g in d.groupby(["SYMBOL", "SERIES"], dropna=False, sort=True):
        isins = [x for x in sorted(g["ISIN"].unique()) if x]
        if len(isins) <= 1:
            continue
        for isin, part in g[g["ISIN"].isin(isins)].groupby("ISIN", sort=True):
            transition_rows.append({
                "SYMBOL": symbol, "SERIES": series, "ISIN": isin,
                "FIRST_OBSERVED_DATE": part["DATE"].min().date().isoformat(),
                "LAST_OBSERVED_DATE": part["DATE"].max().date().isoformat(),
                "OBSERVED_ROWS": int(len(part)),
                "REVIEW_STATUS": "OBSERVED_ISIN_CHANGE_REQUIRES_OFFICIAL_EFFECTIVE_DATE",
                "NOTE": "Observed date bounds are not an official effective date; verify using NSE corporate-action/issuer records.",
            })
    identity_observations = pd.DataFrame(transition_rows)

    summary = {
        "daily_rows": int(len(d)),
        "weekly_rows": int(len(w)),
        "daily_sessions": int(session_count),
        "first_date": d["DATE"].min().date().isoformat() if len(d) else None,
        "last_date": d["DATE"].max().date().isoformat() if len(d) else None,
        "symbol_series_histories": int(len(security)),
        "distinct_isins": int(d.loc[d["ISIN"].ne(""), "ISIN"].nunique()),
        "blank_isin_rows": int(d["ISIN"].eq("").sum()),
        "duplicate_daily_key_rows": int(duplicate_mask.sum()),
        "invalid_ohlcv_rows": int(invalid_ohlc.sum()),
        "histories_below_90pct_observation_coverage": int((security["OBSERVATION_COVERAGE_PCT"] < 90).sum()) if len(security) else 0,
        "histories_with_identity_review": int((security["IDENTITY_STATUS"] != "SINGLE_ISIN").sum()) if len(security) else 0,
        "histories_with_blank_isin_rows": int(security["HAS_BLANK_ISIN"].sum()) if len(security) else 0,
    }
    return security, by_isin, identity_observations, summary


def run_audit(daily_path: str | Path, weekly_path: str | Path, output_dir: str | Path) -> dict:
    daily = _load(daily_path, DAILY_REQUIRED, "DATE")
    weekly = _load(weekly_path, WEEKLY_REQUIRED, "WEEK_END")
    security, by_isin, identity_observations, summary = audit_history(daily, weekly)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    security.to_csv(out / "security_history_coverage.csv", index=False)
    by_isin.to_csv(out / "isin_history_coverage.csv", index=False)
    identity_observations.to_csv(out / "symbol_isin_transition_observations.csv", index=False)
    (out / "history_audit_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily", required=True)
    parser.add_argument("--weekly", required=True)
    parser.add_argument("--out", default="data/phase2_history_audit")
    args = parser.parse_args()
    run_audit(args.daily, args.weekly, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
