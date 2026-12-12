#!/usr/bin/env python3
"""Create an additive, coverage-aware V2 sector/thematic scorecard."""
import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
HISTORY = DATA / "sector_index_rotation_history.csv"
BREADTH = DATA / "sector_participation_history.csv"
LEGACY = DATA / "sector_rotation.csv"
OUTPUT = DATA / "sector_rotation_scorecard_v2.csv"
WEIGHTS = {"RS_21": 4, "RS_63": 8, "RS_126": 12, "RS_252": 16,
           "RS_IMPROVEMENT": 20, "BREADTH": 20, "PRICE_TREND": 10,
           "LEADERSHIP": 10}


def _series_percentile(values, inverse=False):
    ranked = values.rank(pct=True, method="average") * 100
    return 100 - ranked + (100 / len(values)) if inverse and len(values) else ranked


def calculate_scorecard(history, breadth, legacy=None):
    """Rank components within category/date; never assign missing inputs zero."""
    if history.empty:
        return pd.DataFrame(columns=["AS_OF_DATE", "INDEX", "CATEGORY", "V2_SCORE"])
    h = history.copy()
    b = breadth.copy()
    if "AS_OF_DATE" in b:
        b["AS_OF_DATE"] = b["AS_OF_DATE"].astype(str)
    h["AS_OF_DATE"] = h["AS_OF_DATE"].astype(str)
    # Breadth rows are exchange/segment partitions. Only complete partitions
    # contribute to the score; partial coverage is not treated as a full score.
    breadth_rows = []
    breadth_groups = b.groupby(["AS_OF_DATE", "INDEX"]) if {"AS_OF_DATE", "INDEX"}.issubset(b.columns) else []
    for (day, name), group in breadth_groups:
        row = {"AS_OF_DATE": day, "INDEX": name}
        complete = True
        parts = []
        for window in (20, 50, 200):
            value_col = f"ABOVE_{window}DMA_PCT"
            status_col = f"BREADTH_{window}DMA_STATUS"
            eligible = pd.to_numeric(group[f"ELIGIBLE_{window}DMA_COUNT"], errors="coerce") if f"ELIGIBLE_{window}DMA_COUNT" in group else pd.Series(pd.NA, index=group.index, dtype="Float64")
            verified = pd.to_numeric(group["VERIFIED_CONSTITUENT_COUNT"], errors="coerce") if "VERIFIED_CONSTITUENT_COUNT" in group else pd.Series(pd.NA, index=group.index, dtype="Float64")
            vals = pd.to_numeric(group[value_col], errors="coerce") if value_col in group else pd.Series(pd.NA, index=group.index, dtype="Float64")
            is_complete = (group.get(status_col, pd.Series(index=group.index, dtype=object)).eq("AVAILABLE").all()
                           and vals.notna().all() and eligible.notna().all() and verified.notna().all()
                           and (eligible == verified).all())
            if is_complete and eligible.sum() > 0:
                parts.append((vals * eligible).sum() / eligible.sum())
            else:
                complete = False
        if complete and len(parts) == 3:
            row["BREADTH_RAW"] = sum(parts) / 3
            row["BREADTH_STATUS"] = "AVAILABLE"
        else:
            row["BREADTH_RAW"] = pd.NA
            row["BREADTH_STATUS"] = "NOT AVAILABLE"
        lead = pd.to_numeric(group.get("TOP5_CONTRIBUTION_SHARE_PCT"), errors="coerce")
        lead_ok = group.get("LEADERSHIP_STATUS", pd.Series(index=group.index, dtype=object)).eq("AVAILABLE").all()
        row["LEADERSHIP_RAW"] = 100 - float(lead.mean()) if lead_ok and lead.notna().all() else pd.NA
        row["LEADERSHIP_STATUS"] = "AVAILABLE" if pd.notna(row["LEADERSHIP_RAW"]) else "NOT AVAILABLE"
        breadth_rows.append(row)
    br = pd.DataFrame(breadth_rows)
    if not br.empty:
        h = h.merge(br, on=["AS_OF_DATE", "INDEX"], how="left")
    else:
        h["BREADTH_RAW"] = pd.NA; h["BREADTH_STATUS"] = "NOT AVAILABLE"
        h["LEADERSHIP_RAW"] = pd.NA; h["LEADERSHIP_STATUS"] = "NOT AVAILABLE"
    components = {"RS_21": "RS_1M_PP", "RS_63": "RS_3M_PP", "RS_126": "RS_6M_PP",
                  "RS_252": "RS_12M_PP", "RS_IMPROVEMENT": "RS_1M_CHANGE_1M_PP",
                  "BREADTH": "BREADTH_RAW", "LEADERSHIP": "LEADERSHIP_RAW"}
    for component, source in components.items():
        h[component + "_RAW"] = pd.to_numeric(h.get(source), errors="coerce")
        h[component + "_STATUS"] = h[component + "_RAW"].notna().map({True: "AVAILABLE", False: "NOT AVAILABLE"})
    ret1 = pd.to_numeric(h.get("RETURN_1M_PCT"), errors="coerce")
    ret3 = pd.to_numeric(h.get("RETURN_3M_PCT"), errors="coerce")
    h["PRICE_TREND_RAW"] = pd.Series(pd.NA, index=h.index, dtype="Float64")
    h.loc[ret1.notna() & ret3.notna(), "PRICE_TREND_RAW"] = (
        ret1.gt(0).astype(int) + ret3.gt(0).astype(int)
    ) * 50
    h["PRICE_TREND_STATUS"] = h["PRICE_TREND_RAW"].notna().map({True: "AVAILABLE", False: "NOT AVAILABLE"})
    for component in WEIGHTS:
        raw_col = component + "_RAW"
        h[component + "_SCORE"] = pd.NA
    for (_, category), indices in h.groupby(["AS_OF_DATE", "CATEGORY"], sort=False).groups.items():
        for component in WEIGHTS:
            raw_col = component + "_RAW"
            values = h.loc[indices, raw_col].dropna()
            if values.empty:
                continue
            inverse = component == "LEADERSHIP"
            h.loc[values.index, component + "_SCORE"] = _series_percentile(values, inverse)
    def phase(row):
        short = row.get("RS_1M_PP"); medium = row.get("RS_3M_PP"); change = row.get("RS_1M_CHANGE_1M_PP")
        if pd.isna(short) or pd.isna(medium):
            return "NOT AVAILABLE"
        if short == 0 or medium == 0:
            return "NEUTRAL"
        if short > 0 and medium > 0:
            return "WEAKENING" if pd.notna(change) and change < 0 else "LEADING"
        if short > 0 and medium < 0:
            return "IMPROVING"
        if short < 0 and medium < 0:
            return "EARLY ROTATION" if pd.notna(change) and change > 0 else "LAGGING"
        return "WEAKENING"
    h["V2_ROTATION_CLASSIFICATION"] = h.apply(phase, axis=1)
    output = []
    for _, row in h.iterrows():
        available = [c for c in WEIGHTS if pd.notna(row.get(c + "_SCORE"))]
        coverage = sum(WEIGHTS[c] for c in available)
        score = (sum(WEIGHTS[c] * float(row[c + "_SCORE"]) for c in available) / coverage
                 if coverage else pd.NA)
        output.append({"AS_OF_DATE": row["AS_OF_DATE"], "INDEX": row["INDEX"],
                       "CATEGORY": row["CATEGORY"], "V2_SCORE": score,
                       "V2_ROTATION_CLASSIFICATION": row["V2_ROTATION_CLASSIFICATION"],
                       "SCORE_COVERAGE_PCT": coverage, "SCORE_STATUS":
                       "NOT AVAILABLE" if not available else "ACTIVE" if coverage == 100 else "PROVISIONAL",
                       **{c + "_COMPONENT_SCORE": row.get(c + "_SCORE", pd.NA) for c in WEIGHTS},
                       "BREADTH_STATUS": row.get("BREADTH_STATUS", "NOT AVAILABLE"),
                       "LEADERSHIP_STATUS": row.get("LEADERSHIP_STATUS", "NOT AVAILABLE"),
                       "LEGACY_ROTATION_SCORE": pd.NA, "CATEGORY_RANK_V2": pd.NA,
                       "CALCULATION_VERSION": "stage3-scorecard-v2"})
    result = pd.DataFrame(output)
    if legacy is not None and not legacy.empty:
        current = legacy.copy(); current["AS_OF_DATE"] = current["AS_OF_DATE"].astype(str)
        latest = current.sort_values("AS_OF_DATE").drop_duplicates("INDEX", keep="last")
        score_map = latest.set_index("INDEX")["ROTATION_SCORE"].to_dict()
        result["LEGACY_ROTATION_SCORE"] = result["INDEX"].map(score_map)
    # Avoid comparing partial scores to fully covered scores. Rank only complete rows.
    for (_, category, coverage), indices in result.groupby(
            ["AS_OF_DATE", "CATEGORY", "SCORE_COVERAGE_PCT"], dropna=False).groups.items():
        candidates = result.loc[indices]
        if coverage == 100:
            valid = candidates["V2_SCORE"].dropna()
            result.loc[valid.index, "CATEGORY_RANK_V2"] = valid.rank(ascending=False, method="min")
    return result.sort_values(["AS_OF_DATE", "CATEGORY", "CATEGORY_RANK_V2", "INDEX"],
                              na_position="last").reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--history", default=str(HISTORY)); ap.add_argument("--breadth", default=str(BREADTH))
    ap.add_argument("--legacy", default=str(LEGACY)); ap.add_argument("--out", default=str(OUTPUT))
    args = ap.parse_args()
    history = pd.read_csv(args.history) if Path(args.history).exists() else pd.DataFrame()
    breadth = pd.read_csv(args.breadth) if Path(args.breadth).exists() else pd.DataFrame()
    legacy = pd.read_csv(args.legacy) if Path(args.legacy).exists() else None
    result = calculate_scorecard(history, breadth, legacy)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True); result.to_csv(args.out, index=False)
    print(f"V2 scorecard rows: {len(result)}; output: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
