#!/usr/bin/env python3
"""Build sector/index breadth from the latest verified NSE constituent snapshot.

The official constituent feed is a current snapshot, not historical
reconstitution data. The output therefore reports breadth only for dates on
which the effective-dated verified membership and exchange-aware prices overlap.
Missing history remains NOT AVAILABLE rather than being backfilled by inference.
"""
import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
INDEX_INPUT = DATA / "index_master.csv"
PRICES_INPUT = DATA / "normalized" / "security_prices.parquet"
MEMBERS_INPUT = DATA / "reference" / "verified_index_membership.csv"
CALENDAR_INPUT = DATA / "reference" / "trading_calendar.csv"
OUTPUT = DATA / "sector_participation_history.csv"
NA = "NOT AVAILABLE"
WINDOWS = (20, 50, 200)


def calculate_participation(prices, memberships, calendar, dates=None):
    """Calculate DMA breadth from verified effective-dated listing membership.

    Prices require DATE, SECURITY_ID, LISTING_ID, EXCHANGE, LISTING_SEGMENT,
    CLOSE, VERIFICATION_STATUS. Membership requires INDEX, SECURITY_ID,
    LISTING_ID, EXCHANGE, LISTING_SEGMENT, EFFECTIVE_FROM, EFFECTIVE_TO,
    VERIFICATION_STATUS, SOURCE. Calendar requires EXCHANGE, SESSION_DATE,
    SESSION_STATUS, VERIFICATION_STATUS. Weight is optional and is required
    for top-five positive-return contribution concentration.
    """
    price_required = {"DATE", "SECURITY_ID", "LISTING_ID", "EXCHANGE", "LISTING_SEGMENT",
                      "CLOSE", "PRICE_ADJUSTMENT_STATUS", "VERIFICATION_STATUS"}
    member_required = {"INDEX", "SECURITY_ID", "LISTING_ID", "EXCHANGE", "LISTING_SEGMENT",
                       "EFFECTIVE_FROM", "EFFECTIVE_TO", "VERIFICATION_STATUS", "SOURCE"}
    calendar_required = {"EXCHANGE", "SESSION_DATE", "SESSION_STATUS", "SOURCE", "VERIFICATION_STATUS"}
    if (price_required - set(prices.columns) or member_required - set(memberships.columns)
            or calendar_required - set(calendar.columns)):
        return pd.DataFrame(columns=participation_columns())
    p, m, cal = prices.copy(), memberships.copy(), calendar.copy()
    p["DATE"] = pd.to_datetime(p["DATE"], errors="coerce")
    p["CLOSE"] = pd.to_numeric(p["CLOSE"], errors="coerce")
    m["EFFECTIVE_FROM"] = pd.to_datetime(m["EFFECTIVE_FROM"], errors="coerce")
    m["EFFECTIVE_TO"] = pd.to_datetime(m["EFFECTIVE_TO"], errors="coerce")
    cal["SESSION_DATE"] = pd.to_datetime(cal["SESSION_DATE"], errors="coerce")
    for frame in (p, m, cal):
        for column in ("EXCHANGE", "LISTING_SEGMENT", "VERIFICATION_STATUS", "PRICE_ADJUSTMENT_STATUS"):
            if column in frame:
                frame[column] = frame[column].astype("string").str.strip().str.upper()
    p = p.dropna(subset=["DATE", "SECURITY_ID", "LISTING_ID", "EXCHANGE", "LISTING_SEGMENT"])
    p = p[(p["CLOSE"].gt(0)) & p["VERIFICATION_STATUS"].eq("VERIFIED")]
    p["PRICE_ADJUSTMENT_STATUS"] = p["PRICE_ADJUSTMENT_STATUS"].replace({"": "UNKNOWN", "NAN": "UNKNOWN", "<NA>": "UNKNOWN"})
    p = p[p["EXCHANGE"].isin(["NSE", "BSE"])]
    # V1 breadth is restricted to the Main Board universe.
    p = p[p["LISTING_SEGMENT"].eq("MAIN_BOARD")]
    if p.duplicated(["DATE", "LISTING_ID"], keep=False).any():
        raise ValueError("Duplicate DATE/LISTING_ID price observations")
    for column in ("SECURITY_ID", "EXCHANGE", "LISTING_SEGMENT"):
        if p.groupby("LISTING_ID")[column].nunique().gt(1).any():
            raise ValueError(f"A LISTING_ID maps to multiple {column} values")
    m = m[m["VERIFICATION_STATUS"].eq("VERIFIED")]
    m = m[m["SOURCE"].notna() & m["SOURCE"].astype(str).str.strip().ne("")]
    m = m.dropna(subset=["EFFECTIVE_FROM", "SECURITY_ID", "LISTING_ID", "EXCHANGE", "LISTING_SEGMENT"])
    m = m[m["LISTING_SEGMENT"].eq("MAIN_BOARD")]
    m = m[m["EXCHANGE"].isin(["NSE", "BSE"])]
    price_map = p[["LISTING_ID", "SECURITY_ID", "EXCHANGE", "LISTING_SEGMENT"]].drop_duplicates()
    mapped = m.merge(price_map, on="LISTING_ID", how="inner", suffixes=("_MEMBER", "_PRICE"))
    for column in ("SECURITY_ID", "EXCHANGE", "LISTING_SEGMENT"):
        if mapped[f"{column}_MEMBER"].ne(mapped[f"{column}_PRICE"]).any():
            raise ValueError(f"Membership and price {column} disagree for a listing")
    # A tradable security can appear only once in one index at a time. This
    # prevents exchange duplicates from being counted as separate constituents.
    m = m.sort_values(["INDEX", "SECURITY_ID", "EFFECTIVE_FROM"])
    for _, group in m.groupby(["INDEX", "SECURITY_ID"], sort=False):
        previous_end = None
        for position, (_, membership) in enumerate(group.iterrows()):
            start = membership["EFFECTIVE_FROM"]
            if position and (pd.isna(previous_end) or start <= previous_end):
                raise ValueError("Overlapping effective-dated membership rows")
            previous_end = membership["EFFECTIVE_TO"]
    if cal.duplicated(["EXCHANGE", "SESSION_DATE"], keep=False).any():
        raise ValueError("Duplicate verified EXCHANGE/SESSION_DATE calendar rows")
    unknown_calendar = cal[
        cal["SESSION_STATUS"].astype(str).str.upper().eq("UNKNOWN") |
        ~cal["VERIFICATION_STATUS"].eq("VERIFIED")
    ].copy()
    unknown_calendar["SESSION_DATE"] = pd.to_datetime(unknown_calendar["SESSION_DATE"], errors="coerce")
    cal = cal[(cal["SESSION_STATUS"].astype(str).str.upper().isin(["OPEN", "SPECIAL_OPEN"])) &
              cal["VERIFICATION_STATUS"].eq("VERIFIED") & cal["SOURCE"].notna() &
              cal["SOURCE"].astype(str).str.strip().ne("")].dropna(subset=["SESSION_DATE", "EXCHANGE"])
    dates = sorted(pd.to_datetime(dates if dates is not None else cal["SESSION_DATE"].unique()))
    rows = []
    for date in dates:
        active = m[(m["EFFECTIVE_FROM"] <= date) &
                   (m["EFFECTIVE_TO"].isna() | (m["EFFECTIVE_TO"] >= date))]
        for (index, exchange, segment), members in active.groupby(["INDEX", "EXCHANGE", "LISTING_SEGMENT"]):
            exchange_sessions = sorted(cal.loc[cal["EXCHANGE"].eq(exchange) &
                                                cal["SESSION_DATE"].le(date), "SESSION_DATE"].unique())
            if not exchange_sessions or exchange_sessions[-1] != date:
                continue
            member_ids = set(members["LISTING_ID"].astype(str))
            exact = p[(p["DATE"].eq(date)) & p["LISTING_ID"].astype(str).isin(member_ids) &
                      p["EXCHANGE"].eq(exchange) & p["LISTING_SEGMENT"].eq(segment)]
            row = {"AS_OF_DATE": date.date().isoformat(), "INDEX": index,
                   "CATEGORY": (members["CATEGORY"].iloc[0] if "CATEGORY" in members else "Sector"),
                   "EXCHANGE": exchange, "LISTING_SEGMENT": segment,
                   "VERIFIED_CONSTITUENT_COUNT": len(member_ids),
                   "DATA_REASON": ""}
            unresolved = unknown_calendar[
                unknown_calendar["EXCHANGE"].astype(str).str.upper().eq(exchange) &
                unknown_calendar["SESSION_DATE"].le(date)
            ]
            if not unresolved.empty:
                for window in WINDOWS:
                    row[f"ELIGIBLE_{window}DMA_COUNT"] = pd.NA
                    row[f"ABOVE_{window}DMA_PCT"] = pd.NA
                    row[f"BREADTH_{window}DMA_STATUS"] = NA
                row["TOP5_CONTRIBUTION_SHARE_PCT"] = pd.NA
                row["LEADERSHIP_STATUS"] = NA
                row["DATA_REASON"] = "UNRESOLVED EXCHANGE CALENDAR DATE"
                rows.append(row)
                continue
            for window in WINDOWS:
                above = eligible = 0
                required_sessions = exchange_sessions[-window:]
                for listing_id in member_ids:
                    series = p[(p["LISTING_ID"].astype(str) == listing_id) &
                               p["EXCHANGE"].eq(exchange) & p["LISTING_SEGMENT"].eq(segment) &
                               p["DATE"].isin(required_sessions)].sort_values("DATE")
                    current = exact[exact["LISTING_ID"].astype(str).eq(listing_id)]
                    if (len(required_sessions) != window or current.empty or len(series) != window
                            or series["DATE"].iloc[-1] != date or series["PRICE_ADJUSTMENT_STATUS"].nunique() != 1):
                        continue
                    eligible += 1
                    avg = series["CLOSE"].tail(window).mean()
                    above += int(float(current["CLOSE"].iloc[-1]) > avg)
                row[f"ELIGIBLE_{window}DMA_COUNT"] = eligible
                row[f"ABOVE_{window}DMA_PCT"] = (above / eligible * 100) if eligible else pd.NA
                row[f"BREADTH_{window}DMA_STATUS"] = (
                    NA if not eligible else "AVAILABLE" if eligible == len(member_ids) else "PARTIAL"
                )
            # Top-five leadership concentration is the share of positive weighted
            # 1M constituent return contributions attributable to the five largest.
            row["TOP5_CONTRIBUTION_SHARE_PCT"] = pd.NA
            row["LEADERSHIP_STATUS"] = NA
            if "WEIGHT_PCT" in members.columns:
                contributions = []
                complete = True
                required_sessions = exchange_sessions[-22:]
                for _, member in members.iterrows():
                    series = p[(p["LISTING_ID"].astype(str) == str(member["LISTING_ID"])) &
                               p["EXCHANGE"].eq(exchange) & p["LISTING_SEGMENT"].eq(segment) &
                               p["DATE"].isin(required_sessions)].sort_values("DATE")
                    current = series[series["DATE"].eq(date)]
                    weight = pd.to_numeric(pd.Series([member["WEIGHT_PCT"]]), errors="coerce").iloc[0]
                    if (len(required_sessions) != 22 or len(series) != 22 or current.empty
                            or series["DATE"].iloc[-1] != date or series["PRICE_ADJUSTMENT_STATUS"].nunique() != 1
                            or pd.isna(weight) or weight < 0):
                        complete = False
                        continue
                    base_close = series["CLOSE"].iloc[-22]
                    if base_close > 0:
                        ret = (float(current["CLOSE"].iloc[-1]) / float(base_close) - 1) * 100
                        contribution = float(weight) * ret
                        if contribution > 0:
                            contributions.append(contribution)
                total_positive = sum(contributions)
                if complete and total_positive > 0:
                    row["TOP5_CONTRIBUTION_SHARE_PCT"] = min(
                        100.0, sum(sorted(contributions, reverse=True)[:5]) / total_positive * 100
                    )
                    row["LEADERSHIP_STATUS"] = "AVAILABLE"
            if pd.isna(row["TOP5_CONTRIBUTION_SHARE_PCT"]):
                if exact.empty:
                    row["DATA_REASON"] = "NO EXACT-DATE CONSTITUENT PRICES"
                elif "WEIGHT_PCT" not in members.columns:
                    row["DATA_REASON"] = "VERIFIED POINT-IN-TIME WEIGHTS NOT AVAILABLE"
                else:
                    row["DATA_REASON"] = "INCOMPLETE VERIFIED CONSTITUENT RETURNS OR NO POSITIVE CONTRIBUTION"
            else:
                row["DATA_REASON"] = ""
            rows.append(row)
    return pd.DataFrame(rows, columns=participation_columns())


def participation_columns():
    return ["AS_OF_DATE", "INDEX", "CATEGORY", "EXCHANGE", "LISTING_SEGMENT", "VERIFIED_CONSTITUENT_COUNT",
            "ELIGIBLE_20DMA_COUNT", "ABOVE_20DMA_PCT", "BREADTH_20DMA_STATUS",
            "ELIGIBLE_50DMA_COUNT", "ABOVE_50DMA_PCT", "BREADTH_50DMA_STATUS",
            "ELIGIBLE_200DMA_COUNT", "ABOVE_200DMA_PCT", "BREADTH_200DMA_STATUS",
            "TOP5_CONTRIBUTION_SHARE_PCT", "LEADERSHIP_STATUS", "DATA_REASON"]


def unavailable_history(index_master):
    """Emit explicit unavailable rows for sector indices and Nifty 500."""
    frame = index_master.copy()
    frame["DATE"] = pd.to_datetime(frame["DATE"], errors="coerce")
    frame["INDEX"] = frame["INDEX"].astype(str).str.strip()
    frame["CATEGORY"] = frame["CATEGORY"].astype(str).str.strip()
    benchmark_dates = sorted(frame["DATE"].dropna().unique())
    indices = frame.loc[frame["CATEGORY"].eq("Sector"), "INDEX"].dropna().unique().tolist()
    indices = sorted(set(indices) | {"Nifty 500"})
    rows = []
    for date in benchmark_dates:
        for index in indices:
            source = frame[(frame["DATE"].eq(date)) & frame["INDEX"].eq(index)]
            category = source["CATEGORY"].iloc[-1] if not source.empty else ("Broad" if index == "Nifty 500" else "Sector")
            rows.append({"AS_OF_DATE": pd.Timestamp(date).date().isoformat(), "INDEX": index,
                         "CATEGORY": category, "EXCHANGE": NA,
                         "LISTING_SEGMENT": NA, "VERIFIED_CONSTITUENT_COUNT": pd.NA,
                         "ELIGIBLE_20DMA_COUNT": pd.NA, "ABOVE_20DMA_PCT": pd.NA,
                         "BREADTH_20DMA_STATUS": NA, "ELIGIBLE_50DMA_COUNT": pd.NA,
                         "ABOVE_50DMA_PCT": pd.NA, "BREADTH_50DMA_STATUS": NA,
                         "ELIGIBLE_200DMA_COUNT": pd.NA, "ABOVE_200DMA_PCT": pd.NA,
                         "BREADTH_200DMA_STATUS": NA, "TOP5_CONTRIBUTION_SHARE_PCT": pd.NA,
                         "LEADERSHIP_STATUS": NA,
                         "DATA_REASON": "VERIFIED EFFECTIVE-DATED CONSTITUENT MAPPING AND LISTING IDENTITIES NOT AVAILABLE"})
    return pd.DataFrame(rows, columns=participation_columns())


def add_missing_group_rows(result, index_master):
    """Keep known index/date combinations visible when mapping data is absent."""
    expected = unavailable_history(index_master)
    if result.empty:
        return expected
    seen = set(zip(result["AS_OF_DATE"].astype(str), result["INDEX"].astype(str)))
    missing = expected[[ (str(row.AS_OF_DATE), str(row.INDEX)) not in seen
                         for row in expected.itertuples(index=False) ]]
    if missing.empty:
        return result
    return pd.concat([result, missing], ignore_index=True).sort_values(
        ["AS_OF_DATE", "INDEX", "EXCHANGE", "LISTING_SEGMENT"], na_position="last"
    ).reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--indices", default=str(INDEX_INPUT))
    parser.add_argument("--prices", default=str(PRICES_INPUT))
    parser.add_argument("--members", default=str(MEMBERS_INPUT))
    parser.add_argument("--calendar", default=str(CALENDAR_INPUT))
    parser.add_argument("--out", default=str(OUTPUT))
    args = parser.parse_args()
    index_master = pd.read_csv(args.indices)
    if Path(args.prices).exists() and Path(args.members).exists() and Path(args.calendar).exists():
        prices = pd.read_parquet(args.prices)
        if "TRADE_DATE" in prices.columns and "DATE" not in prices.columns:
            prices = prices.rename(columns={"TRADE_DATE": "DATE"})
        members = pd.read_csv(args.members)
        calendar = pd.read_csv(args.calendar)
        result = calculate_participation(prices, members, calendar)
    else:
        result = unavailable_history(index_master)
    result = add_missing_group_rows(result, index_master)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.out, index=False)
    print(f"Participation rows: {len(result)}; output: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
