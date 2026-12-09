#!/usr/bin/env python3
"""Phase 4 V1: normalize and score company fundamentals from a traceable CSV.

This module deliberately separates data collection from scoring. Input values must
come from a disclosed source and be marked VERIFIED. Missing metrics are not zero.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "data/fundamentals/fundamentals_input.csv"
DEFAULT_OUTPUT = ROOT / "data/fundamentals/fundamental_scores.csv"

REQUIRED = {
    "ISIN", "SYMBOL", "BOARD", "PERIOD_TYPE", "PERIOD_END", "STATEMENT_BASIS", "CURRENCY_UNIT",
    "REVENUE", "PAT", "CFO", "TOTAL_DEBT", "TOTAL_EQUITY", "ROCE_PCT",
    "ORDER_BOOK", "CAPEX", "CAPACITY_ADDITION",
    "SOURCE_NAME", "SOURCE_URL", "REPORTED_DATE", "VERIFICATION_STATUS",
}
NUMERIC = ["REVENUE", "PAT", "CFO", "TOTAL_DEBT", "TOTAL_EQUITY",
           "ROCE_PCT", "ORDER_BOOK", "CAPEX", "CAPACITY_ADDITION"]


def load_fundamentals(path: str | Path) -> pd.DataFrame:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Fundamental input file not found: {p}")
    return validate_fundamentals(pd.read_csv(p))


def validate_fundamentals(frame: pd.DataFrame) -> pd.DataFrame:
    missing = REQUIRED - set(frame.columns)
    if missing:
        raise ValueError(f"Fundamentals input missing columns: {sorted(missing)}")
    d = frame.copy()
    for col in ("ISIN", "SYMBOL", "BOARD", "PERIOD_TYPE", "STATEMENT_BASIS", "CURRENCY_UNIT", "SOURCE_NAME",
                "SOURCE_URL", "VERIFICATION_STATUS"):
        d[col] = d[col].fillna("").astype(str).str.strip()
    d["PERIOD_END"] = pd.to_datetime(d["PERIOD_END"], errors="coerce")
    d["REPORTED_DATE"] = pd.to_datetime(d["REPORTED_DATE"], errors="coerce")
    d["PERIOD_TYPE"] = d["PERIOD_TYPE"].str.upper()
    d["BOARD"] = d["BOARD"].str.upper()
    d["STATEMENT_BASIS"] = d["STATEMENT_BASIS"].str.upper()
    d["CURRENCY_UNIT"] = d["CURRENCY_UNIT"].str.upper()
    if not d["PERIOD_TYPE"].isin(["Q", "FY", "TTM"]).all():
        raise ValueError("PERIOD_TYPE must be Q, FY or TTM")
    if not d["BOARD"].isin(["MAIN_BOARD", "SME"]).all():
        raise ValueError("BOARD must be MAIN_BOARD or SME")
    if not d["STATEMENT_BASIS"].isin(["CONSOLIDATED", "STANDALONE"]).all():
        raise ValueError("STATEMENT_BASIS must be CONSOLIDATED or STANDALONE")
    if d["CURRENCY_UNIT"].eq("").any():
        raise ValueError("CURRENCY_UNIT is required; do not mix units silently")
    if (d["ISIN"].str.len() != 12).any():
        raise ValueError("Every record must have a 12-character ISIN")
    for col in NUMERIC:
        d[col] = pd.to_numeric(d[col], errors="coerce")
    if d["PERIOD_END"].isna().any():
        raise ValueError("Invalid or missing PERIOD_END")
    if d.duplicated(["ISIN", "PERIOD_TYPE", "PERIOD_END", "STATEMENT_BASIS", "CURRENCY_UNIT"]).any():
        raise ValueError("Duplicate ISIN/PERIOD_TYPE/PERIOD_END/STATEMENT_BASIS/CURRENCY_UNIT records")
    if (d["REVENUE"].dropna() < 0).any() or (d["TOTAL_DEBT"].dropna() < 0).any():
        raise ValueError("Revenue and total debt cannot be negative")
    if (d["TOTAL_EQUITY"].dropna() < 0).any():
        raise ValueError("Negative equity needs manual review; do not score leverage")
    return d.sort_values(["ISIN", "PERIOD_TYPE", "PERIOD_END"]).reset_index(drop=True)


def _growth(current, previous):
    if pd.isna(current) or pd.isna(previous) or previous <= 0:
        return pd.NA
    return (current / previous - 1.0) * 100.0


def _score_growth(value, full_at=20.0):
    if pd.isna(value):
        return pd.NA
    # Negative growth scores zero; 0% to +20% scales linearly.
    return max(0.0, min(1.0, float(value) / full_at)) * 15.0


def _score_roce(value):
    if pd.isna(value):
        return pd.NA
    return max(0.0, min(1.0, float(value) / 20.0)) * 15.0


def _score_cfo_pat(value):
    if pd.isna(value):
        return pd.NA
    return max(0.0, min(1.0, float(value))) * 10.0


def _score_debt_equity(value):
    if pd.isna(value):
        return pd.NA
    if value <= 0.3: return 15.0
    if value <= 0.5: return 12.0
    if value <= 1.0: return 8.0
    if value <= 2.0: return 4.0
    return 0.0


def _score_order_book(value):
    if pd.isna(value): return pd.NA
    if value >= 2.0: return 10.0
    if value >= 1.0: return 7.0
    if value >= 0.5: return 4.0
    return 0.0


def _score_capex(value):
    if pd.isna(value): return pd.NA
    if value >= 10.0: return 5.0
    if value >= 5.0: return 3.0
    return 0.0


def calculate_fundamental_scores(frame: pd.DataFrame) -> pd.DataFrame:
    d = validate_fundamentals(frame)
    rows = []
    # Compare growth only within the same board, statement basis and currency unit.
    # A standalone result must never be compared with a consolidated result, and
    # a change in reported units must start a new comparable history.
    group_cols = ["ISIN", "PERIOD_TYPE", "BOARD", "STATEMENT_BASIS", "CURRENCY_UNIT"]
    for (isin, period_type, board, statement_basis, currency_unit), g in d.groupby(group_cols, sort=True):
        g = g.sort_values("PERIOD_END").reset_index(drop=True)
        for i, current in g.iterrows():
            previous = None
            if i > 0:
                candidates = g.iloc[:i].copy()
                candidates["DAY_GAP"] = (current["PERIOD_END"] - candidates["PERIOD_END"]).dt.days
                candidates = candidates[candidates["DAY_GAP"].between(300, 430)]
                if not candidates.empty:
                    previous = candidates.iloc[-1]
            rev_growth = _growth(current["REVENUE"], previous["REVENUE"] if previous is not None else pd.NA)
            pat_growth = _growth(current["PAT"], previous["PAT"] if previous is not None else pd.NA)
            cfo_pat = (current["CFO"] / current["PAT"]
                       if pd.notna(current["CFO"]) and pd.notna(current["PAT"]) and current["PAT"] > 0
                       else pd.NA)
            debt_equity = (current["TOTAL_DEBT"] / current["TOTAL_EQUITY"]
                           if pd.notna(current["TOTAL_DEBT"]) and pd.notna(current["TOTAL_EQUITY"])
                           and current["TOTAL_EQUITY"] > 0 else pd.NA)
            order_revenue = (current["ORDER_BOOK"] / current["REVENUE"]
                             if pd.notna(current["ORDER_BOOK"]) and pd.notna(current["REVENUE"])
                             and current["REVENUE"] > 0 else pd.NA)
            capex_revenue = (current["CAPEX"] / current["REVENUE"] * 100
                             if pd.notna(current["CAPEX"]) and pd.notna(current["REVENUE"])
                             and current["REVENUE"] > 0 else pd.NA)

            metrics = {
                "SALES_GROWTH": _score_growth(rev_growth),
                "PAT_GROWTH": _score_growth(pat_growth),
                "CFO_PAT": _score_cfo_pat(cfo_pat),
                "CFO_POSITIVE": (10.0 if current["CFO"] > 0 else 0.0) if pd.notna(current["CFO"]) else pd.NA,
                "ROCE": _score_roce(current["ROCE_PCT"]),
                "DEBT_EQUITY": _score_debt_equity(debt_equity),
                "ORDER_BOOK": _score_order_book(order_revenue),
                "CAPEX": _score_capex(capex_revenue),
                "CAPACITY_ADDITION": (5.0 if current["CAPACITY_ADDITION"] > 0 else 0.0)
                                     if pd.notna(current["CAPACITY_ADDITION"]) else pd.NA,
            }
            available = [v for v in metrics.values() if pd.notna(v)]
            raw_score = float(sum(available))
            # Weight represented by observed metrics; no penalty for missing disclosures.
            weights = {"SALES_GROWTH": 15, "PAT_GROWTH": 15, "CFO_PAT": 10,
                       "CFO_POSITIVE": 10, "ROCE": 15, "DEBT_EQUITY": 15,
                       "ORDER_BOOK": 10, "CAPEX": 5, "CAPACITY_ADDITION": 5}
            available_weight = sum(weights[k] for k, v in metrics.items() if pd.notna(v))
            coverage = available_weight
            normalized = raw_score / available_weight * 100 if available_weight else pd.NA
            verified = current["VERIFICATION_STATUS"].upper() == "VERIFIED"
            rows.append({
                "ISIN": isin, "SYMBOL": current["SYMBOL"], "BOARD": current["BOARD"],
                "PERIOD_TYPE": period_type, "PERIOD_END": current["PERIOD_END"].date().isoformat(),
                "STATEMENT_BASIS": current["STATEMENT_BASIS"], "CURRENCY_UNIT": current["CURRENCY_UNIT"],
                "REVENUE": current["REVENUE"], "PAT": current["PAT"], "CFO": current["CFO"],
                "REVENUE_GROWTH_YOY_PCT": rev_growth, "PAT_GROWTH_YOY_PCT": pat_growth,
                "CFO_TO_PAT": cfo_pat, "DEBT_TO_EQUITY": debt_equity,
                "ROCE_PCT": current["ROCE_PCT"], "ORDER_BOOK_TO_REVENUE": order_revenue,
                "CAPEX_TO_REVENUE_PCT": capex_revenue, "CAPACITY_ADDITION": current["CAPACITY_ADDITION"],
                **{f"SCORE_{k}": v for k, v in metrics.items()},
                "SCORE_RAW": raw_score, "DATA_COVERAGE_PCT": coverage,
                "SCORE_NORMALIZED": normalized,
                "SCORE_STATUS": ("UNVERIFIED_SOURCE" if not verified else
                                 "INSUFFICIENT_DATA" if coverage < 60 else "AVAILABLE"),
                "SOURCE_NAME": current["SOURCE_NAME"], "SOURCE_URL": current["SOURCE_URL"],
                "REPORTED_DATE": current["REPORTED_DATE"].date().isoformat()
                                 if pd.notna(current["REPORTED_DATE"]) else "",
                "VERIFICATION_STATUS": current["VERIFICATION_STATUS"],
            })
    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values(["PERIOD_END", "ISIN", "PERIOD_TYPE"]).reset_index(drop=True)
    return out


def latest_scores(scores: pd.DataFrame) -> pd.DataFrame:
    if scores.empty:
        return scores.copy()
    d = scores.copy()
    d["PERIOD_END"] = pd.to_datetime(d["PERIOD_END"])
    return (d.sort_values(["PERIOD_END", "ISIN"])
             .groupby("ISIN", as_index=False, sort=True).tail(1)
             .sort_values(["BOARD", "SCORE_NORMALIZED"], ascending=[True, False], na_position="last")
             .reset_index(drop=True))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    args = ap.parse_args()
    source = load_fundamentals(args.input)
    scores = calculate_fundamental_scores(source)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    scores.to_csv(args.out, index=False)
    latest_scores(scores).to_csv(args.out.with_name("latest_fundamental_scores.csv"), index=False)
    print(f"Fundamental period scores: {len(scores)}")
    print(f"Latest securities: {len(latest_scores(scores))}")
    print(f"Output: {args.out}")


if __name__ == "__main__":
    main()
