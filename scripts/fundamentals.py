#!/usr/bin/env python3
"""Point-in-time fundamental scorecard from user-supplied verified company records."""
import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
INPUT = DATA / "reference" / "fundamental_observations.csv"
INDEX_INPUT = DATA / "index_master.csv"
MASTER_INPUT = DATA / "reference" / "security_master.csv"
OUTPUT = DATA / "fundamental_quality_history.csv"
COMPONENT_WEIGHTS = {"GROWTH": 20, "PROFITABILITY": 20, "CASH_FLOW": 15,
                     "BALANCE_SHEET": 15, "CAPITAL_EFFICIENCY": 10,
                     "EXPANSION": 10, "ORDER_BOOK": 10}
REQUIRED = ["SECURITY_ID", "PERIOD_END", "PERIOD_TYPE", "PUBLICATION_DATE", "SOURCE",
            "VERIFICATION_STATUS", "CURRENCY_UNIT", "CONSOLIDATION_BASIS"]
NUMERIC = ["REVENUE", "REVENUE_GROWTH_PCT", "NET_PROFIT", "NET_PROFIT_GROWTH_PCT",
           "OPERATING_PROFIT", "OPERATING_MARGIN_PCT", "EPS", "ROE_PCT", "ROCE_PCT",
           "DEBT_TO_EQUITY", "CFO", "FCF", "PROMOTER_HOLDING_PCT", "PROMOTER_HOLDING_CHANGE_PP",
           "CAPEX_GROWTH_PCT", "ORDER_BOOK_GROWTH_PCT", "ROA_PCT", "CURRENT_RATIO",
           "SHARES_OUTSTANDING", "GROSS_MARGIN_PCT", "ASSET_TURNOVER", "LONG_TERM_DEBT"]
OUTPUT_COLUMNS = ["AS_OF_DATE", "SECURITY_ID", "PERIOD_END", "PERIOD_TYPE", "PUBLICATION_DATE", "SOURCE",
                  "VERIFICATION_STATUS", "CURRENCY_UNIT", "CONSOLIDATION_BASIS",
                  "SECTOR_ID", "INDUSTRY_ID", "THEME_IDS", "CLASSIFICATION_STATUS",
                  "FUNDAMENTAL_SCORE", "SCORE_COVERAGE_PCT", "SCORE_STATUS"]
OUTPUT_COLUMNS += NUMERIC
OUTPUT_COLUMNS += [f"{name}_SCORE" for name in COMPONENT_WEIGHTS]
OUTPUT_COLUMNS += ["QUALITY_RANK", "PIOTROSKI_F_SCORE", "F_SCORE_STATUS", "CALCULATION_VERSION"]


def _bounded_score(value, cutoffs):
    if pd.isna(value):
        return pd.NA
    score = 0
    for threshold, points in cutoffs:
        if value >= threshold:
            score = points
    return score


def score_record(row):
    """Return transparent component scores; missing inputs have no score."""
    def metric(name):
        value = pd.to_numeric(pd.Series([row.get(name)]), errors="coerce").iloc[0]
        return value
    component = {}
    growth = [_bounded_score(metric("REVENUE_GROWTH_PCT"), [(0, 50), (10, 100)]),
              _bounded_score(metric("NET_PROFIT_GROWTH_PCT"), [(0, 50), (10, 100)])]
    growth = [x for x in growth if pd.notna(x)]
    component["GROWTH"] = sum(growth) / len(growth) if growth else pd.NA
    net_profit = metric("NET_PROFIT")
    net_profit_score = (100 if net_profit > 0 else 0) if pd.notna(net_profit) else pd.NA
    profitability = [_bounded_score(metric("OPERATING_MARGIN_PCT"), [(0, 50), (10, 100)]),
                     net_profit_score]
    profitability = [x for x in profitability if pd.notna(x)]
    component["PROFITABILITY"] = sum(profitability) / len(profitability) if profitability else pd.NA
    cash = [100 if metric("CFO") > 0 else 0 if pd.notna(metric("CFO")) else pd.NA,
            100 if metric("FCF") >= 0 else 0 if pd.notna(metric("FCF")) else pd.NA]
    cash = [x for x in cash if pd.notna(x)]
    component["CASH_FLOW"] = sum(cash) / len(cash) if cash else pd.NA
    debt = metric("DEBT_TO_EQUITY")
    component["BALANCE_SHEET"] = (_bounded_score(-debt, [(-2, 0), (-1, 50), (-.5, 75), (0, 100)])
                                  if pd.notna(debt) else pd.NA)
    efficiency = [_bounded_score(metric("ROE_PCT"), [(0, 50), (10, 75), (15, 100)]),
                  _bounded_score(metric("ROCE_PCT"), [(0, 50), (10, 75), (15, 100)])]
    efficiency = [x for x in efficiency if pd.notna(x)]
    component["CAPITAL_EFFICIENCY"] = sum(efficiency) / len(efficiency) if efficiency else pd.NA
    expansion_values = [_bounded_score(metric("CAPEX_GROWTH_PCT"), [(0, 50), (10, 100)])]
    expansion_values = [x for x in expansion_values if pd.notna(x)]
    component["EXPANSION"] = sum(expansion_values) / len(expansion_values) if expansion_values else pd.NA
    order_score = _bounded_score(metric("ORDER_BOOK_GROWTH_PCT"), [(0, 50), (10, 100)])
    component["ORDER_BOOK"] = order_score
    available = [name for name, value in component.items() if pd.notna(value)]
    coverage = sum(COMPONENT_WEIGHTS[name] for name in available)
    score = (sum(COMPONENT_WEIGHTS[name] * component[name] for name in available) / coverage
             if coverage else pd.NA)
    return component, score, coverage


def piotroski_score(current, previous):
    """Compute F-score only when all nine current and comparative inputs exist."""
    if previous is None:
        return pd.NA
    required_current = {"ROA_PCT", "CFO", "NET_PROFIT", "DEBT_TO_EQUITY", "CURRENT_RATIO",
                        "SHARES_OUTSTANDING", "GROSS_MARGIN_PCT", "ASSET_TURNOVER"}
    if any(pd.isna(current.get(k)) for k in required_current):
        return pd.NA
    if any(pd.isna(previous.get(k)) for k in ("ROA_PCT", "DEBT_TO_EQUITY", "CURRENT_RATIO",
                                               "SHARES_OUTSTANDING", "GROSS_MARGIN_PCT", "ASSET_TURNOVER")):
        return pd.NA
    comparisons = [current["ROA_PCT"] > 0, current["CFO"] > 0,
                   current["ROA_PCT"] > previous["ROA_PCT"],
                   current["DEBT_TO_EQUITY"] < previous["DEBT_TO_EQUITY"],
                   current["CURRENT_RATIO"] > previous["CURRENT_RATIO"],
                   current["SHARES_OUTSTANDING"] <= previous["SHARES_OUTSTANDING"],
                   current["GROSS_MARGIN_PCT"] > previous["GROSS_MARGIN_PCT"],
                   current["ASSET_TURNOVER"] > previous["ASSET_TURNOVER"],
                   current["CFO"] > current["NET_PROFIT"]]
    return int(sum(bool(x) for x in comparisons))


def calculate_fundamentals(observations, as_of_dates=None, classifications=None):
    if observations.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)
    missing = set(REQUIRED) - set(observations.columns)
    if missing:
        raise ValueError(f"fundamental observations missing columns: {sorted(missing)}")
    data = observations.copy()
    data["PERIOD_END"] = pd.to_datetime(data["PERIOD_END"], errors="coerce")
    data["PUBLICATION_DATE"] = pd.to_datetime(data["PUBLICATION_DATE"], errors="coerce")
    data["VERIFICATION_STATUS"] = data["VERIFICATION_STATUS"].astype(str).str.upper().str.strip()
    if not data["VERIFICATION_STATUS"].isin(["VERIFIED", "PENDING_VERIFICATION", "PROVISIONAL", "REJECTED"]).all():
        raise ValueError("Unsupported fundamental VERIFICATION_STATUS")
    data = data.dropna(subset=["SECURITY_ID", "PERIOD_END", "PUBLICATION_DATE"])
    data["CONSOLIDATION_BASIS"] = data["CONSOLIDATION_BASIS"].astype(str).str.upper().str.strip()
    if not data["CONSOLIDATION_BASIS"].isin(["STANDALONE", "CONSOLIDATED"]).all():
        raise ValueError("CONSOLIDATION_BASIS must be STANDALONE or CONSOLIDATED")
    data["CURRENCY_UNIT"] = data["CURRENCY_UNIT"].astype(str).str.strip()
    if data["CURRENCY_UNIT"].isin(["", "nan", "None"]).any():
        raise ValueError("Fundamental observations require an explicit currency/unit")
    duplicate_keys = ["SECURITY_ID", "PERIOD_END", "PERIOD_TYPE", "PUBLICATION_DATE", "CONSOLIDATION_BASIS"]
    if data.duplicated(duplicate_keys, keep=False).any():
        raise ValueError("Duplicate fundamental security/period/publication rows")
    for col in NUMERIC:
        if col not in data:
            data[col] = pd.NA
        data[col] = pd.to_numeric(data[col], errors="coerce")
    dates = sorted(pd.to_datetime(as_of_dates, errors="coerce").dropna().unique()) if as_of_dates is not None else sorted(data["PUBLICATION_DATE"].unique())
    class_map = None
    if classifications is not None and not classifications.empty:
        required_class = {"SECURITY_ID", "SECTOR_ID", "INDUSTRY_ID", "THEME_IDS", "EFFECTIVE_FROM",
                          "EFFECTIVE_TO", "VERIFICATION_STATUS", "SOURCE"}
        if required_class - set(classifications.columns):
            raise ValueError(f"verified security classification missing: {sorted(required_class - set(classifications.columns))}")
        class_map = classifications.copy()
        class_map["EFFECTIVE_FROM"] = pd.to_datetime(class_map["EFFECTIVE_FROM"], errors="coerce")
        class_map["EFFECTIVE_TO"] = pd.to_datetime(class_map["EFFECTIVE_TO"], errors="coerce")
        class_map["VERIFICATION_STATUS"] = class_map["VERIFICATION_STATUS"].astype(str).str.strip().str.upper()
        class_map = class_map[class_map["VERIFICATION_STATUS"].eq("VERIFIED") &
                              class_map["SOURCE"].notna() & class_map["SOURCE"].astype(str).str.strip().ne("")]
    result = []
    for date in dates:
        published = data[data["PUBLICATION_DATE"] <= date]
        latest = published.sort_values(["PUBLICATION_DATE", "PERIOD_END"]).drop_duplicates(
            ["SECURITY_ID", "PERIOD_TYPE", "CONSOLIDATION_BASIS"], keep="last"
        )
        for _, row in latest.iterrows():
            verified = row["VERIFICATION_STATUS"] == "VERIFIED" and pd.notna(row.get("SOURCE")) and str(row.get("SOURCE")).strip() != ""
            components, score, coverage = score_record(row) if verified else ({k: pd.NA for k in COMPONENT_WEIGHTS}, pd.NA, 0)
            comparative = published[(published["VERIFICATION_STATUS"].eq("VERIFIED")) &
                                    (published["SECURITY_ID"].eq(row["SECURITY_ID"])) &
                                    (published["PERIOD_TYPE"].eq(row["PERIOD_TYPE"])) &
                                    (published["CONSOLIDATION_BASIS"].eq(row["CONSOLIDATION_BASIS"])) &
                                    (published["PERIOD_END"].lt(row["PERIOD_END"])) &
                                    (published["PERIOD_END"].between(row["PERIOD_END"] - pd.Timedelta(days=430),
                                                                      row["PERIOD_END"] - pd.Timedelta(days=300)))]
            prior_row = comparative.sort_values("PERIOD_END").iloc[-1] if not comparative.empty else None
            fscore = piotroski_score(row, prior_row) if verified and prior_row is not None else pd.NA
            sector = industry = themes = "NOT AVAILABLE"
            classification_status = "NOT AVAILABLE"
            if class_map is not None:
                mapping = class_map[(class_map["SECURITY_ID"].astype(str).eq(str(row["SECURITY_ID"]))) &
                                    class_map["EFFECTIVE_FROM"].le(date) &
                                    (class_map["EFFECTIVE_TO"].isna() | class_map["EFFECTIVE_TO"].ge(date))]
                if len(mapping) == 1:
                    sector, industry, themes = (mapping.iloc[0].get(k, "NOT AVAILABLE") for k in ("SECTOR_ID", "INDUSTRY_ID", "THEME_IDS"))
                    classification_status = "VERIFIED"
                elif len(mapping) > 1:
                    classification_status = "DATA QUALITY ERROR"
            result.append({"AS_OF_DATE": pd.Timestamp(date).date().isoformat(), "SECURITY_ID": row["SECURITY_ID"],
                           "PERIOD_END": row["PERIOD_END"].date().isoformat(), "PERIOD_TYPE": row["PERIOD_TYPE"],
                           "PUBLICATION_DATE": row["PUBLICATION_DATE"].date().isoformat(), "SOURCE": row["SOURCE"],
                           "VERIFICATION_STATUS": row["VERIFICATION_STATUS"],
                           "CURRENCY_UNIT": row["CURRENCY_UNIT"],
                           "CONSOLIDATION_BASIS": row["CONSOLIDATION_BASIS"],
                           **{name: row.get(name, pd.NA) for name in NUMERIC},
                           "SECTOR_ID": sector,
                           "INDUSTRY_ID": industry, "THEME_IDS": themes,
                           "CLASSIFICATION_STATUS": classification_status, "FUNDAMENTAL_SCORE": score,
                           "SCORE_COVERAGE_PCT": coverage,
                           "SCORE_STATUS": "PENDING VERIFICATION" if row["VERIFICATION_STATUS"] != "VERIFIED" else
                           "DATA QUALITY ERROR" if not pd.notna(row.get("SOURCE")) or str(row.get("SOURCE")).strip() == "" else
                           "NOT AVAILABLE" if not coverage else "ACTIVE" if coverage == 100 else "PROVISIONAL",
                           **{f"{name}_SCORE": components[name] for name in COMPONENT_WEIGHTS},
                           "QUALITY_RANK": pd.NA, "PIOTROSKI_F_SCORE": fscore,
                           "F_SCORE_STATUS": "AVAILABLE" if pd.notna(fscore) else "INSUFFICIENT VERIFIED COMPARATIVE HISTORY OR INPUTS",
                           "CALCULATION_VERSION": "fundamental-quality-v1"})
    output = pd.DataFrame(result, columns=OUTPUT_COLUMNS)
    if not output.empty:
        full = output[output["SCORE_STATUS"].eq("ACTIVE") & output["FUNDAMENTAL_SCORE"].notna() & output["SECTOR_ID"].ne("NOT AVAILABLE")]
        for _, rows in full.groupby(["AS_OF_DATE", "SECTOR_ID", "PERIOD_TYPE", "CONSOLIDATION_BASIS"]):
            output.loc[rows.index, "QUALITY_RANK"] = rows["FUNDAMENTAL_SCORE"].rank(ascending=False, method="min")
    return output


def main():
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument("--input", default=str(INPUT))
    ap.add_argument("--indices", default=str(INDEX_INPUT)); ap.add_argument("--out", default=str(OUTPUT)); args = ap.parse_args()
    if Path(args.input).exists():
        observations = pd.read_csv(args.input)
        if not MASTER_INPUT.exists():
            raise SystemExit("Fundamental scoring requires the verified Main Board security master.")
        master = pd.read_csv(MASTER_INPUT, dtype=str, keep_default_na=False)
        required_master = {"SECURITY_ID", "LISTING_SEGMENT", "VERIFICATION_STATUS"}
        if required_master - set(master.columns):
            raise ValueError(f"security master missing: {sorted(required_master - set(master.columns))}")
        eligible_ids = set(master.loc[
            master["LISTING_SEGMENT"].astype(str).str.upper().eq("MAIN_BOARD") &
            master["VERIFICATION_STATUS"].astype(str).str.upper().eq("VERIFIED"),
            "SECURITY_ID"
        ])
        observations = observations[observations["SECURITY_ID"].astype(str).isin(eligible_ids)].copy()
        dates = pd.to_datetime(pd.read_csv(args.indices)["DATE"], errors="coerce").dropna().unique() if Path(args.indices).exists() else None
        class_path = DATA / "reference" / "verified_security_classification.csv"
        classes = pd.read_csv(class_path) if class_path.exists() else None
        result = calculate_fundamentals(observations, dates, classes)
    else:
        result = pd.DataFrame(columns=OUTPUT_COLUMNS)
        print("Fundamental analysis is NOT AVAILABLE: verified fundamental_observations.csv is missing.")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True); result.to_csv(args.out, index=False)
    print(f"Fundamental score rows: {len(result)}; output: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
