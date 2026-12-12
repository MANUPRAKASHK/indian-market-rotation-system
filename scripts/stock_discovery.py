#!/usr/bin/env python3
"""Stock RS, completed-period zero-line scans, and technical setup research.

This module requires exchange-aware verified price rows. It does not infer
security identity, segment, listing dates, or missing prices.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PRICE_FILE = DATA / "normalized" / "security_prices.parquet"
INDEX_FILE = DATA / "index_master.csv"
CALENDAR_FILE = DATA / "reference" / "trading_calendar.csv"
CLASSIFICATION_FILE = DATA / "reference" / "verified_security_classification.csv"
DAILY_OUT = DATA / "stock_rs_daily_history.csv"
WEEKLY_OUT = DATA / "stock_rs_weekly_history.csv"
MONTHLY_OUT = DATA / "stock_rs_monthly_history.csv"
TECH_OUT = DATA / "stock_discovery_history.csv"
HORIZONS = (5, 10, 15, 21, 30, 60, 63, 123)
NA = "NOT AVAILABLE"
STREAK_FILTERS = {"WEEKLY": (10, 20, 30, 40, 55), "MONTHLY": (3, 6, 9, 12, 24)}
PRICE_COLUMNS = ["TRADE_DATE", "SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE",
                 "LISTING_SEGMENT", "EXCHANGE_SECURITY_CODE", "SYMBOL", "SERIES",
                 "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME", "PRICE_ADJUSTMENT_STATUS",
                 "PRICE_SOURCE", "VERIFICATION_STATUS"]
DAILY_COLUMNS = ["AS_OF_DATE", "SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE", "LISTING_SEGMENT",
                 "SYMBOL", "SERIES", "SECTOR_ID", "INDUSTRY_ID", "THEME_IDS", "MARKET_CAP_GROUP", "CLASSIFICATION_STATUS",
                 "STOCK_CLOSE", "VOLUME", "NIFTY500_CLOSE", "PRICE_ADJUSTMENT_STATUS"]
for _h in HORIZONS:
    DAILY_COLUMNS.extend([f"STOCK_RETURN_{_h}S_PCT", f"NIFTY500_RETURN_{_h}S_PCT",
                          f"RS_{_h}S_PP", f"RS_STATUS_{_h}S"])
DAILY_COLUMNS += ["RS_IMPROVEMENT_30S_PP", "RS_IMPROVEMENT_STATUS", "RS_SIDE_30S", "PREVIOUS_RS_30S_PP",
                  "RS_CROSSOVER_30S_DIRECTION", "ADJUSTMENT_RISK", "RS_RANK_5S", "RS_RANK_30S", "RS_RANK_60S", "RS_RANK_123S"]
PERIOD_COLUMNS = ["FREQUENCY", "AS_OF_DATE", "PERIOD_START", "PERIOD_END", "PERIOD_STATUS",
                  "SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE", "LISTING_SEGMENT", "SYMBOL", "SERIES",
                  "SECTOR_ID", "INDUSTRY_ID", "THEME_IDS", "MARKET_CAP_GROUP", "CLASSIFICATION_STATUS",
                  "RS_LOOKBACK_SESSIONS", "STOCK_RETURN_123S_PCT", "NIFTY500_RETURN_123S_PCT",
                  "RS_CLOSE_PP", "RS_STATUS", "RS_SIDE", "PREVIOUS_PERIOD_RS_PP", "CROSSOVER_DIRECTION",
                  "CONSECUTIVE_PERIODS_ABOVE_ZERO", "PRICE_ADJUSTMENT_STATUS", "ADJUSTMENT_RISK"]
TECH_COLUMNS = ["TIMEFRAME", "AS_OF_DATE", "SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE", "LISTING_SEGMENT", "SYMBOL", "SERIES",
                "SECTOR_ID", "INDUSTRY_ID", "THEME_IDS", "MARKET_CAP_GROUP", "CLASSIFICATION_STATUS",
                "CLOSE", "EMA_9", "EMA_20", "EMA_50", "EMA_200", "DISTANCE_EMA20_PCT", "DISTANCE_EMA50_PCT",
                "DISTANCE_EMA200_PCT", "AVG_VOLUME_20S", "VOLUME_VS_AVG20_PCT", "HIGH_52W", "LOW_52W",
                "BASE_DEPTH_60S_PCT", "RANGE_5S_PCT", "RANGE_10S_PCT", "RANGE_20S_PCT", "RANGE_40S_PCT",
                "RANGE_60S_PCT", "VOLATILITY_CONTRACTION_RATIO", "BASE_DURATION_SESSIONS",
                "DISTANCE_FROM_20D_HIGH_PCT", "PRICE_STATUS", "RS_STATUS", "PATTERN_STATUS"]
PATTERNS = ["EARLY_RS_IMPROVEMENT", "NEAR_20EMA_PULLBACK", "EMA_BULLISH_ALIGNMENT", "ABOVE_200DMA",
            "EMA_20_50_CROSS_RECENT", "TIGHT_CONSOLIDATION", "VCP_CANDIDATE", "HIGHER_LOWS_SIMILAR_HIGHS",
            "CUP_HANDLE_CANDIDATE", "BULLISH_FLAG_CANDIDATE", "WEEKLY_BREAKOUT_PREPARATION",
            "MONTHLY_BREAKOUT_PREPARATION", "EXTENDED_BASE_BREAKOUT", "RS_UP_PRICE_CONSOLIDATION",
            "20EMA_HOLDING_UPTREND"]
TECH_COLUMNS += [f"{x}_STATUS" for x in PATTERNS]
TECH_COLUMNS += ["RS_SCORE", "TREND_SCORE", "CONSOLIDATION_SCORE", "VOLATILITY_SCORE", "VOLUME_SCORE",
                 "BREAKOUT_PROXIMITY_SCORE", "MARKET_SUPPORT_SCORE", "SECTOR_SUPPORT_SCORE", "OPPORTUNITY_SCORE",
                 "SCORE_COVERAGE_PCT", "SCORE_STATUS", "OPPORTUNITY_CLASSIFICATION", "CALCULATION_VERSION"]


def _clean_prices(prices):
    missing = set(PRICE_COLUMNS) - set(prices.columns)
    if missing:
        raise ValueError(f"normalized prices missing columns: {sorted(missing)}")
    p = prices.copy()
    p["TRADE_DATE"] = pd.to_datetime(p["TRADE_DATE"], errors="coerce")
    p["CLOSE"] = pd.to_numeric(p["CLOSE"], errors="coerce")
    for col in ("OPEN", "HIGH", "LOW", "VOLUME"):
        p[col] = pd.to_numeric(p[col], errors="coerce")
    for col in ("EXCHANGE", "LISTING_SEGMENT", "VERIFICATION_STATUS", "PRICE_ADJUSTMENT_STATUS"):
        p[col] = p[col].astype("string").str.strip().str.upper()
    # V1 universe is NSE + BSE Main Board only. SME records may exist in
    # source archives but must never enter stock discovery or its rankings.
    p = p[(p["VERIFICATION_STATUS"].eq("VERIFIED")) & p["CLOSE"].gt(0) &
          p["EXCHANGE"].isin(["NSE", "BSE"]) & p["LISTING_SEGMENT"].eq("MAIN_BOARD")]
    p = p.dropna(subset=["TRADE_DATE", "SECURITY_ID", "LISTING_ID"])
    if p.duplicated(["TRADE_DATE", "LISTING_ID"], keep=False).any():
        raise ValueError("Duplicate TRADE_DATE/LISTING_ID price rows")
    for field in ("SECURITY_ID", "EXCHANGE", "LISTING_SEGMENT"):
        if p.groupby("LISTING_ID")[field].nunique().gt(1).any():
            raise ValueError(f"LISTING_ID changes {field}")
    return p.sort_values(["LISTING_ID", "TRADE_DATE"]).reset_index(drop=True)


def apply_verified_classification(output, mappings=None):
    """Attach verified effective-dated mappings with vectorized interval lookup."""
    result = output.copy()
    columns = ("SECTOR_ID", "INDUSTRY_ID", "THEME_IDS", "MARKET_CAP_GROUP")
    for column in columns:
        result[column] = NA
    result["CLASSIFICATION_STATUS"] = "NOT AVAILABLE"
    if mappings is None or mappings.empty or result.empty:
        return result
    required = {"SECURITY_ID", "SECTOR_ID", "INDUSTRY_ID", "THEME_IDS", "MARKET_CAP_GROUP",
                "EFFECTIVE_FROM", "EFFECTIVE_TO", "VERIFICATION_STATUS", "SOURCE"}
    if required - set(mappings.columns):
        raise ValueError(f"verified classification mapping missing: {sorted(required - set(mappings.columns))}")
    mapping = mappings.copy()
    mapping["SECURITY_ID"] = mapping["SECURITY_ID"].astype(str)
    mapping["EFFECTIVE_FROM"] = pd.to_datetime(mapping["EFFECTIVE_FROM"], errors="coerce")
    mapping["EFFECTIVE_TO"] = pd.to_datetime(mapping["EFFECTIVE_TO"], errors="coerce")
    mapping["VERIFICATION_STATUS"] = mapping["VERIFICATION_STATUS"].astype(str).str.strip().str.upper()
    mapping = mapping[mapping["VERIFICATION_STATUS"].eq("VERIFIED") &
                      mapping["SOURCE"].notna() & mapping["SOURCE"].astype(str).str.strip().ne("")]
    if mapping["EFFECTIVE_FROM"].isna().any():
        raise ValueError("Verified classification mapping has invalid EFFECTIVE_FROM")
    mapping = mapping.sort_values(["SECURITY_ID", "EFFECTIVE_FROM"])
    for security, group in mapping.groupby("SECURITY_ID", sort=False):
        starts = group["EFFECTIVE_FROM"].to_numpy(dtype="datetime64[ns]")
        ends = group["EFFECTIVE_TO"].to_numpy(dtype="datetime64[ns]")
        if len(starts) > 1:
            overlap = np.isnat(ends[:-1]) | (starts[1:] <= ends[:-1])
            if overlap.any():
                raise ValueError(f"Overlapping verified classification mapping for {security}")

    # Resolve the effective interval for all rows of a security in one NumPy
    # search instead of constructing a pandas DataFrame mask for every row.
    dates = pd.to_datetime(result["AS_OF_DATE"], errors="coerce").to_numpy(dtype="datetime64[ns]")
    securities = result["SECURITY_ID"].astype(str)
    assigned = {column: np.full(len(result), NA, dtype=object) for column in columns}
    statuses = np.full(len(result), "PENDING VERIFICATION", dtype=object)
    row_groups = result.groupby(securities, sort=False).indices
    mapping_groups = {security: group for security, group in mapping.groupby("SECURITY_ID", sort=False)}
    for security, positions in row_groups.items():
        candidates = mapping_groups.get(str(security))
        if candidates is None:
            continue
        starts = candidates["EFFECTIVE_FROM"].to_numpy(dtype="datetime64[ns]")
        ends = candidates["EFFECTIVE_TO"].to_numpy(dtype="datetime64[ns]")
        row_dates = dates[positions]
        interval_indices = np.searchsorted(starts, row_dates, side="right") - 1
        has_candidate = interval_indices >= 0
        active = np.zeros(len(positions), dtype=bool)
        candidate_positions = np.flatnonzero(has_candidate)
        if len(candidate_positions):
            selected = interval_indices[candidate_positions]
            selected_ends = ends[selected]
            active[candidate_positions] = np.isnat(selected_ends) | (selected_ends >= row_dates[candidate_positions])
        if not active.any():
            continue
        target_positions = positions[active]
        selected = interval_indices[active]
        for column in columns:
            assigned[column][target_positions] = candidates[column].to_numpy()[selected]
        statuses[target_positions] = "VERIFIED"
    for column in columns:
        result[column] = assigned[column]
    result["CLASSIFICATION_STATUS"] = statuses
    return result

def _benchmark_sessions(index_history):
    idx = index_history.copy()
    idx["DATE"] = pd.to_datetime(idx["DATE"], errors="coerce")
    idx["CLOSE"] = pd.to_numeric(idx["CLOSE"], errors="coerce")
    idx["INDEX"] = idx["INDEX"].astype(str).str.strip()
    idx = idx[(idx["INDEX"].eq("Nifty 500")) & idx["CLOSE"].gt(0)].dropna(subset=["DATE"])
    if idx.duplicated("DATE", keep=False).any():
        raise ValueError("Duplicate Nifty 500 date observations")
    if idx.empty:
        raise ValueError("Nifty 500 benchmark observations are required")
    return idx.set_index("DATE")["CLOSE"].sort_index()


def calculate_daily_rs(prices, index_history):
    """Calculate daily RS using NumPy lookups; preserve exact-date and basis checks."""
    p = _clean_prices(prices)
    bench = _benchmark_sessions(index_history)
    dates = bench.index
    date_values = dates.to_numpy(dtype="datetime64[ns]")
    bench_values = bench.to_numpy(dtype=float)
    rows = []
    listing_groups = list(p.groupby("LISTING_ID", sort=True))
    total_listings = len(listing_groups)
    identity_columns = ["SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE",
                        "LISTING_SEGMENT", "SYMBOL", "SERIES"]

    for listing_number, (listing, group) in enumerate(listing_groups, start=1):
        by_date = group.set_index("TRADE_DATE").sort_index()
        stock_dates = by_date.index.to_numpy(dtype="datetime64[ns]")
        closes = by_date["CLOSE"].to_numpy(dtype=float)
        volumes = by_date["VOLUME"].to_numpy()
        adjustments = by_date["PRICE_ADJUSTMENT_STATUS"].to_numpy(dtype=object)
        identities = {column: by_date[column].to_numpy(dtype=object)
                      for column in identity_columns}

        # Prefix counts make adjustment-basis validation O(number of distinct
        # basis labels), avoiding repeated DataFrame interval filters.
        basis_labels = pd.Series(adjustments).dropna().unique().tolist()
        basis_prefix = {}
        for label in basis_labels:
            matches = pd.Series(adjustments).eq(label).fillna(False).to_numpy(dtype=np.int64)
            basis_prefix[label] = np.concatenate(([0], np.cumsum(matches)))

        def interval_basis(start_date, end_date):
            left = int(np.searchsorted(stock_dates, start_date, side="left"))
            right = int(np.searchsorted(stock_dates, end_date, side="right"))
            if right <= left:
                return None, 0
            found = []
            for label, prefix in basis_prefix.items():
                if prefix[right] - prefix[left] > 0:
                    found.append(label)
                    if len(found) > 1:
                        return None, 2
            return (found[0], 1) if found else (None, 0)

        for i, date_value in enumerate(date_values):
            identity_pos = int(np.searchsorted(stock_dates, date_value, side="right")) - 1
            if identity_pos < 0:
                continue
            exact_pos = identity_pos if stock_dates[identity_pos] == date_value else -1
            date = dates[i]
            record = {column: identities[column][identity_pos] for column in identity_columns}
            record.update({
                "AS_OF_DATE": date.date().isoformat(),
                "STOCK_CLOSE": closes[exact_pos] if exact_pos >= 0 else pd.NA,
                "VOLUME": volumes[exact_pos] if exact_pos >= 0 else pd.NA,
                "NIFTY500_CLOSE": bench_values[i],
                "PRICE_ADJUSTMENT_STATUS": adjustments[exact_pos] if exact_pos >= 0 else NA,
            })

            for horizon in HORIZONS:
                status = "INSUFFICIENT HISTORY" if i < horizon else NA
                stock_return = benchmark_return = relative_strength = pd.NA
                if i >= horizon:
                    base_date = date_values[i - horizon]
                    if pd.isna(bench_values[i]) or pd.isna(bench_values[i - horizon]):
                        status = "BENCHMARK MISSING"
                    else:
                        base_pos = int(np.searchsorted(stock_dates, base_date, side="left"))
                        if (exact_pos < 0 or base_pos >= len(stock_dates) or
                                stock_dates[base_pos] != base_date):
                            status = "MISSING EXACT-DATE PRICE"
                        else:
                            _, basis_count = interval_basis(base_date, date_value)
                            if basis_count != 1:
                                status = "MIXED ADJUSTMENT BASIS" if basis_count > 1 else "NOT AVAILABLE"
                            else:
                                stock_return = (closes[exact_pos] / closes[base_pos] - 1) * 100
                                benchmark_return = (bench_values[i] / bench_values[i - horizon] - 1) * 100
                                relative_strength = stock_return - benchmark_return
                                status = "AVAILABLE"
                record[f"STOCK_RETURN_{horizon}S_PCT"] = stock_return
                record[f"NIFTY500_RETURN_{horizon}S_PCT"] = benchmark_return
                record[f"RS_{horizon}S_PP"] = relative_strength
                record[f"RS_STATUS_{horizon}S"] = status

            rs30 = record["RS_30S_PP"]
            prior = None
            if i >= 60:
                prior_i = i - 30
                prior_base = date_values[prior_i - 30]
                prior_end = date_values[prior_i]
                prior_end_pos = int(np.searchsorted(stock_dates, prior_end, side="left"))
                prior_base_pos = int(np.searchsorted(stock_dates, prior_base, side="left"))
                if (prior_end_pos < len(stock_dates) and prior_base_pos < len(stock_dates) and
                        stock_dates[prior_end_pos] == prior_end and
                        stock_dates[prior_base_pos] == prior_base):
                    _, basis_count = interval_basis(prior_base, prior_end)
                    if basis_count == 1:
                        prior_stock = (closes[prior_end_pos] / closes[prior_base_pos] - 1) * 100
                        prior_benchmark = (bench_values[prior_i] / bench_values[prior_i - 30] - 1) * 100
                        prior = prior_stock - prior_benchmark
            change = rs30 - prior if pd.notna(rs30) and prior is not None else pd.NA
            record["RS_IMPROVEMENT_30S_PP"] = change
            record["RS_IMPROVEMENT_STATUS"] = (
                "AVAILABLE" if pd.notna(change) else "INSUFFICIENT HISTORY OR PRICE"
            )

            previous_rs = pd.NA
            if i > 0 and i - 1 >= 30:
                prior_i = i - 1
                prior_date = date_values[prior_i]
                prior_base = date_values[prior_i - 30]
                prior_date_pos = int(np.searchsorted(stock_dates, prior_date, side="left"))
                prior_base_pos = int(np.searchsorted(stock_dates, prior_base, side="left"))
                if (prior_date_pos < len(stock_dates) and prior_base_pos < len(stock_dates) and
                        stock_dates[prior_date_pos] == prior_date and
                        stock_dates[prior_base_pos] == prior_base):
                    _, basis_count = interval_basis(prior_base, prior_date)
                    if basis_count == 1:
                        previous_rs = (
                            (closes[prior_date_pos] / closes[prior_base_pos] - 1) * 100 -
                            (bench_values[prior_i] / bench_values[prior_i - 30] - 1) * 100
                        )
            record["PREVIOUS_RS_30S_PP"] = previous_rs
            record["RS_SIDE_30S"] = (
                "ABOVE ZERO" if pd.notna(rs30) and rs30 > 0 else
                "BELOW ZERO" if pd.notna(rs30) and rs30 < 0 else
                "ON ZERO" if pd.notna(rs30) else NA
            )
            if pd.isna(rs30) or pd.isna(previous_rs):
                record["RS_CROSSOVER_30S_DIRECTION"] = NA
            elif rs30 > 0 >= previous_rs:
                record["RS_CROSSOVER_30S_DIRECTION"] = "CROSSED ABOVE ZERO"
            elif rs30 < 0 <= previous_rs:
                record["RS_CROSSOVER_30S_DIRECTION"] = "CROSSED BELOW ZERO"
            else:
                record["RS_CROSSOVER_30S_DIRECTION"] = "NO CROSSOVER"

            basis = str(record["PRICE_ADJUSTMENT_STATUS"]).upper()
            record["ADJUSTMENT_RISK"] = (
                "MIXED ADJUSTMENT BASIS: RS UNAVAILABLE"
                if any(record[f"RS_STATUS_{horizon}S"] == "MIXED ADJUSTMENT BASIS"
                       for horizon in HORIZONS)
                else "POTENTIALLY DISTORTED: UNADJUSTED HISTORY" if basis == "UNADJUSTED"
                else "ADJUSTMENT BASIS UNKNOWN" if basis in {"UNKNOWN", "<NA>", "NAN"}
                else "REVIEW BASIS"
            )
            rows.append(record)

        if listing_number % 250 == 0 or listing_number == total_listings:
            print(f"Daily RS progress: {listing_number}/{total_listings} listings; "
                  f"{len(rows)} output rows.", flush=True)

    result = pd.DataFrame(rows, columns=DAILY_COLUMNS)
    if not result.empty:
        for horizon in HORIZONS:
            result[f"RS_RANK_{horizon}S"] = result.groupby("AS_OF_DATE")[
                f"RS_{horizon}S_PP"
            ].rank(ascending=False, method="min")
    return result


def calculate_period_rs(prices, index_history, calendar, frequency):
    """Sample trailing 123-session return spread at verified completed period closes."""
    frequency = frequency.upper()
    if frequency not in {"WEEKLY", "MONTHLY"}:
        raise ValueError("frequency must be WEEKLY or MONTHLY")
    p = _clean_prices(prices)
    bench = _benchmark_sessions(index_history)
    rows = []
    if calendar is None:
        unverified_rows = []
        all_periods = sorted(set(bench.index.to_period("W-SUN" if frequency == "WEEKLY" else "M")))
        for period in all_periods:
            period_dates = bench.index[bench.index.to_period("W-SUN" if frequency == "WEEKLY" else "M") == period]
            end_date = period_dates[-1]
            if end_date == bench.index.max():
                status = "PENDING CALENDAR VERIFICATION: LAST PERIOD NOT CERTIFIED COMPLETE"
            else:
                status = "PENDING CALENDAR VERIFICATION"
            for listing, g in p.groupby("LISTING_ID", sort=True):
                available = g[g["TRADE_DATE"].le(end_date)]
                if available.empty:
                    continue
                identity = available.iloc[-1]
                unverified_rows.append({"FREQUENCY": frequency, "AS_OF_DATE": end_date.date().isoformat(),
                    "PERIOD_START": period.start_time.date().isoformat(), "PERIOD_END": period.end_time.date().isoformat(),
                    "PERIOD_STATUS": status, "SECURITY_ID": identity["SECURITY_ID"], "LISTING_ID": listing,
                    "ISIN": identity["ISIN"], "EXCHANGE": identity["EXCHANGE"], "LISTING_SEGMENT": identity["LISTING_SEGMENT"],
                    "SYMBOL": identity["SYMBOL"], "SERIES": identity["SERIES"], "RS_LOOKBACK_SESSIONS": 123,
                    "STOCK_RETURN_123S_PCT": pd.NA, "NIFTY500_RETURN_123S_PCT": pd.NA, "RS_CLOSE_PP": pd.NA,
                    "RS_STATUS": "PENDING CALENDAR VERIFICATION", "RS_SIDE": NA, "PREVIOUS_PERIOD_RS_PP": pd.NA,
                    "CROSSOVER_DIRECTION": NA, "CONSECUTIVE_PERIODS_ABOVE_ZERO": 0,
                    "PRICE_ADJUSTMENT_STATUS": identity["PRICE_ADJUSTMENT_STATUS"],
                    "ADJUSTMENT_RISK": NA})
        return pd.DataFrame(unverified_rows, columns=PERIOD_COLUMNS)
    cal = calendar.copy()
    if "SOURCE" not in cal.columns:
        raise ValueError("verified calendar requires SOURCE")
    cal["SESSION_DATE"] = pd.to_datetime(cal["SESSION_DATE"], errors="coerce").dt.normalize()
    cal["EXCHANGE"] = cal["EXCHANGE"].astype(str).str.upper().str.strip()
    cal["SESSION_STATUS"] = cal["SESSION_STATUS"].astype(str).str.upper().str.strip()
    cal["VERIFICATION_STATUS"] = cal["VERIFICATION_STATUS"].astype(str).str.upper().str.strip()
    if cal["SESSION_DATE"].isna().any():
        raise ValueError("Invalid calendar session date")
    allowed_sessions = ["OPEN", "SPECIAL_OPEN", "HOLIDAY", "CANCELLED", "UNKNOWN"]
    allowed_verification = ["VERIFIED", "PENDING_VERIFICATION", "PROVISIONAL", "REJECTED"]
    if not cal["SESSION_STATUS"].isin(allowed_sessions).all():
        raise ValueError("Unsupported calendar SESSION_STATUS")
    if not cal["VERIFICATION_STATUS"].isin(allowed_verification).all():
        raise ValueError("Unsupported calendar VERIFICATION_STATUS")
    nse_calendar = cal[cal["EXCHANGE"].eq("NSE")].copy()
    if nse_calendar.duplicated("SESSION_DATE", keep=False).any():
        raise ValueError("Duplicate NSE calendar session records")
    known_statuses = ["OPEN", "SPECIAL_OPEN", "HOLIDAY", "CANCELLED"]
    known_calendar = nse_calendar[
        nse_calendar["VERIFICATION_STATUS"].eq("VERIFIED") &
        nse_calendar["SESSION_STATUS"].isin(known_statuses) &
        nse_calendar["SOURCE"].notna() &
        nse_calendar["SOURCE"].astype(str).str.strip().ne("")
    ].copy()
    open_calendar = known_calendar[
        known_calendar["SESSION_STATUS"].isin(["OPEN", "SPECIAL_OPEN"])
    ].copy()
    if open_calendar.empty:
        return calculate_period_rs(p, index_history, None, frequency)
    period_for = lambda d: d.to_period("W-SUN") if frequency == "WEEKLY" else d.to_period("M")
    nse_calendar["PERIOD"] = nse_calendar["SESSION_DATE"].map(period_for)
    known_calendar["PERIOD"] = known_calendar["SESSION_DATE"].map(period_for)
    open_calendar["PERIOD"] = open_calendar["SESSION_DATE"].map(period_for)
    all_periods = sorted(nse_calendar["PERIOD"].dropna().unique())
    if not all_periods:
        return pd.DataFrame(columns=PERIOD_COLUMNS)
    calendar_start = nse_calendar["SESSION_DATE"].min()
    calendar_coverage_through = known_calendar["SESSION_DATE"].max()
    last_benchmark = bench.index.max()
    listing_groups = {listing: g.set_index("TRADE_DATE").sort_index()
                      for listing, g in p.groupby("LISTING_ID", sort=True)}
    for period in all_periods:
        period_start = period.start_time.normalize()
        period_end = period.end_time.normalize()
        # Do not certify a period that begins before the available calendar.
        if period_start < calendar_start:
            continue
        period_rows = nse_calendar[nse_calendar["PERIOD"].eq(period)].copy()
        expected_weekdays = pd.date_range(period_start, period_end, freq="B").normalize()
        recorded_dates = set(period_rows["SESSION_DATE"].dropna())
        missing_weekdays = set(expected_weekdays) - recorded_dates
        unknown_rows = period_rows[
            period_rows["SESSION_STATUS"].eq("UNKNOWN") |
            ~period_rows["VERIFICATION_STATUS"].eq("VERIFIED")
        ]
        period_unknown = bool(missing_weekdays or not unknown_rows.empty)
        expected_boundary = expected_weekdays.max() if len(expected_weekdays) else period_end
        special_dates = period_rows.loc[
            period_rows["SESSION_STATUS"].eq("SPECIAL_OPEN"), "SESSION_DATE"
        ]
        if not special_dates.empty:
            expected_boundary = max(expected_boundary, special_dates.max())
        sessions = open_calendar.loc[open_calendar["PERIOD"].eq(period), "SESSION_DATE"].sort_values()
        exact_close_date = sessions.iloc[-1] if not sessions.empty else pd.NaT
        calendar_complete = (not period_unknown and pd.notna(calendar_coverage_through) and
                             calendar_coverage_through >= expected_boundary)
        completed = (calendar_complete and pd.notna(exact_close_date) and
                     exact_close_date <= last_benchmark and exact_close_date in bench.index)
        # Phase 4 scans completed weekly/monthly periods only. A missing,
        # unknown, or still-live period is omitted rather than emitted as a
        # provisional crossover candidate.
        if not completed:
            continue
        end_date = exact_close_date
        previous_period = period - 1
        prior_sessions = open_calendar.loc[
            open_calendar["PERIOD"].eq(previous_period), "SESSION_DATE"
        ].sort_values()
        prior_period_close = prior_sessions.iloc[-1] if not prior_sessions.empty else pd.NaT
        # A period is eligible only with 123 benchmark sessions plus exact stock prices at both endpoints.
        if pd.isna(end_date) or end_date not in bench.index:
            b_ret = pd.NA; base_date = pd.NaT
        else:
            bench_idx = bench.index.get_indexer([end_date])[0]
            base_date = bench.index[bench_idx-123] if bench_idx >= 123 else pd.NaT
            b_ret = (bench.loc[end_date] / bench.loc[base_date] - 1) * 100 if pd.notna(base_date) else pd.NA
        for listing, g in listing_groups.items():
            identity_rows = g.loc[:end_date] if pd.notna(end_date) else g.iloc[0:0]
            if identity_rows.empty:
                continue
            identity = identity_rows.iloc[-1]
            status = "AVAILABLE" if completed else "INCOMPLETE PERIOD OR CALENDAR VERIFICATION"
            stock_ret = rs = pd.NA
            adjustment = NA
            if completed and pd.isna(base_date):
                status = "INSUFFICIENT HISTORY"
            elif completed:
                if end_date not in g.index or base_date not in g.index:
                    status = "MISSING EXACT-DATE PRICE"
                else:
                    interval = g[(g.index >= base_date) & (g.index <= end_date)]
                    basis = interval["PRICE_ADJUSTMENT_STATUS"].dropna().unique()
                    if len(basis) != 1:
                        status = "MIXED ADJUSTMENT BASIS" if len(basis) > 1 else NA
                    else:
                        adjustment = basis[0]
                        stock_ret = (g.loc[end_date, "CLOSE"] / g.loc[base_date, "CLOSE"] - 1) * 100
                        rs = stock_ret - b_ret
            record = {"FREQUENCY": frequency, "AS_OF_DATE": end_date.date().isoformat() if pd.notna(end_date) else NA,
                      "PERIOD_START": period_start.date().isoformat(), "PERIOD_END": period_end.date().isoformat(),
                      "PERIOD_STATUS": "COMPLETE" if completed else "INCOMPLETE",
                      "SECURITY_ID": identity["SECURITY_ID"], "LISTING_ID": listing, "ISIN": identity["ISIN"],
                      "EXCHANGE": identity["EXCHANGE"], "LISTING_SEGMENT": identity["LISTING_SEGMENT"],
                      "SYMBOL": identity["SYMBOL"], "SERIES": identity["SERIES"],
                      "RS_LOOKBACK_SESSIONS": 123, "STOCK_RETURN_123S_PCT": stock_ret,
                      "NIFTY500_RETURN_123S_PCT": b_ret, "RS_CLOSE_PP": rs, "RS_STATUS": status,
                      "RS_SIDE": "ABOVE ZERO" if pd.notna(rs) and rs > 0 else "BELOW ZERO" if pd.notna(rs) and rs < 0 else "ON ZERO" if pd.notna(rs) else NA,
                      "PREVIOUS_PERIOD_RS_PP": pd.NA, "CROSSOVER_DIRECTION": NA,
                      "CONSECUTIVE_PERIODS_ABOVE_ZERO": 0, "PRICE_ADJUSTMENT_STATUS": adjustment,
                      "ADJUSTMENT_RISK": ("POTENTIALLY DISTORTED: UNADJUSTED HISTORY" if adjustment == "UNADJUSTED"
                                           else "ADJUSTMENT BASIS UNKNOWN" if adjustment in {"UNKNOWN", NA}
                                           else "REVIEW BASIS")}
            rows.append(record)
    out = pd.DataFrame(rows, columns=PERIOD_COLUMNS)
    if out.empty:
        return out
    out = out.sort_values(["LISTING_ID", "PERIOD_START"]).reset_index(drop=True)
    for listing, indices in out.groupby("LISTING_ID").groups.items():
        streak, previous = 0, None
        prev_period = None
        for i in indices:
            row = out.loc[i]
            curr_period = period_for(pd.Timestamp(row["PERIOD_START"]))
            adjacent = prev_period is not None and curr_period - prev_period == 1
            if row["RS_STATUS"] == "AVAILABLE" and pd.notna(row["RS_CLOSE_PP"]):
                if row["RS_CLOSE_PP"] > 0:
                    streak = streak + 1 if adjacent and previous is not None and previous > 0 else 1
                else:
                    streak = 0
                if adjacent and previous is not None and row["RS_CLOSE_PP"] > 0 >= previous:
                    direction = "CROSSED ABOVE ZERO"
                elif adjacent and previous is not None and row["RS_CLOSE_PP"] < 0 <= previous:
                    direction = "CROSSED BELOW ZERO"
                else:
                    direction = "NO CROSSOVER"
                out.at[i, "PREVIOUS_PERIOD_RS_PP"] = previous if adjacent else pd.NA
                out.at[i, "CROSSOVER_DIRECTION"] = direction if adjacent and previous is not None else NA
                out.at[i, "CONSECUTIVE_PERIODS_ABOVE_ZERO"] = streak
                previous = float(row["RS_CLOSE_PP"])
            else:
                streak, previous = 0, None
                out.at[i, "PREVIOUS_PERIOD_RS_PP"] = pd.NA
                out.at[i, "CROSSOVER_DIRECTION"] = NA
                out.at[i, "CONSECUTIVE_PERIODS_ABOVE_ZERO"] = 0
            prev_period = curr_period
    return out


def calculate_technical_setups(prices, daily_rs=None, market_environment=None,
                               sector_scorecard=None, benchmark_mapping=None,
                               timeframe="DAILY", analysis_as_of=None):
    """Create explainable chart-pattern candidates; flags are research screens, not signals."""
    p = _clean_prices(prices)
    rs_latest = {}
    as_of_date = pd.Timestamp(analysis_as_of) if analysis_as_of is not None else p["TRADE_DATE"].max()
    if daily_rs is not None and not daily_rs.empty:
        if analysis_as_of is None:
            as_of_date = pd.to_datetime(daily_rs["AS_OF_DATE"], errors="coerce").max()
        latest_rs = daily_rs.sort_values("AS_OF_DATE").drop_duplicates("LISTING_ID", keep="last")
        rs_latest = latest_rs.set_index("LISTING_ID").to_dict("index")
    market_scores = {}
    if market_environment is not None and not market_environment.empty:
        regime_score = {"STRONG": 100, "SUPPORTIVE": 80, "NEUTRAL": 50, "WEAK": 20, "VERY WEAK": 0}
        market_scores = dict(zip(market_environment["AS_OF_DATE"].astype(str),
                                 market_environment["MARKET_ENVIRONMENT"].map(regime_score)))
    sector_mappings = []
    active_sector_scores = pd.DataFrame()
    if sector_scorecard is not None and benchmark_mapping is not None and not sector_scorecard.empty and not benchmark_mapping.empty:
        bm = benchmark_mapping.copy()
        required = {"GROUP_TYPE", "GROUP_ID", "BENCHMARK_INDEX", "EFFECTIVE_FROM", "EFFECTIVE_TO", "SOURCE", "VERIFICATION_STATUS"}
        if required - set(bm.columns):
            raise ValueError(f"group benchmark mapping missing: {sorted(required - set(bm.columns))}")
        bm["EFFECTIVE_FROM"] = pd.to_datetime(bm["EFFECTIVE_FROM"], errors="coerce")
        bm["EFFECTIVE_TO"] = pd.to_datetime(bm["EFFECTIVE_TO"], errors="coerce")
        bm = bm[(bm["GROUP_TYPE"].astype(str).str.upper().eq("SECTOR")) &
                bm["VERIFICATION_STATUS"].astype(str).str.upper().eq("VERIFIED") &
                bm["SOURCE"].notna() & bm["EFFECTIVE_FROM"].notna()]
        active_sector_scores = sector_scorecard[sector_scorecard["SCORE_STATUS"].eq("ACTIVE")].copy()
        for _, mapping in bm.iterrows():
            sector_mappings.append({"group": str(mapping["GROUP_ID"]), "benchmark": str(mapping["BENCHMARK_INDEX"]),
                                    "from": mapping["EFFECTIVE_FROM"], "to": mapping["EFFECTIVE_TO"]})
    records = []
    for listing, g in p.groupby("LISTING_ID", sort=True):
        g = g.sort_values("TRADE_DATE").reset_index(drop=True)
        if g.empty:
            continue
        stale = g["TRADE_DATE"].max() != as_of_date
        close = g["CLOSE"].astype(float)
        last, n = float(close.iloc[-1]), len(g)
        emas = {w: close.ewm(span=w, adjust=False, min_periods=w).mean() for w in (9, 20, 50, 200)}
        vol20 = g["VOLUME"].tail(20).mean() if g["VOLUME"].tail(20).notna().all() else np.nan
        volume_ratio = (g["VOLUME"].iloc[-1] / vol20) if pd.notna(vol20) and vol20 > 0 else np.nan
        high = g["HIGH"].fillna(close); low = g["LOW"].fillna(close)
        dist20 = (last / emas[20].iloc[-1] - 1) * 100 if pd.notna(emas[20].iloc[-1]) else np.nan
        dist50 = (last / emas[50].iloc[-1] - 1) * 100 if pd.notna(emas[50].iloc[-1]) else np.nan
        dist200 = (last / emas[200].iloc[-1] - 1) * 100 if pd.notna(emas[200].iloc[-1]) else np.nan
        flags = {name: NA for name in PATTERNS}
        def flag(name, value, sufficient=True):
            flags[name] = ("YES" if value else "NO") if sufficient else "INSUFFICIENT HISTORY"
        ema20, ema50, ema200 = (emas[x].iloc[-1] for x in (20, 50, 200))
        flag("EMA_BULLISH_ALIGNMENT", pd.notna(ema200) and last > ema20 > ema50 > ema200, n >= 200)
        flag("ABOVE_200DMA", pd.notna(ema200) and last > ema200, n >= 200)
        flag("NEAR_20EMA_PULLBACK", pd.notna(ema20) and abs(dist20) <= 3 and ema20 > ema50, n >= 50)
        if n >= 21:
            cross = ((emas[20].iloc[-21:-1] <= emas[50].iloc[-21:-1]) & (emas[20].iloc[-20:] > emas[50].iloc[-20:])).any()
            flag("EMA_20_50_CROSS_RECENT", cross, n >= 51)
        else:
            flag("EMA_20_50_CROSS_RECENT", False, False)
        ranges = {}
        for w in (3, 5, 10, 20, 26, 40, 60, 126):
            ranges[w] = ((high.tail(w).max() / low.tail(w).min() - 1) * 100) if n >= w and low.tail(w).min() > 0 else np.nan
        flag("TIGHT_CONSOLIDATION", pd.notna(ranges[20]) and ranges[20] <= 12, n >= 20)
        vol_std_short = close.pct_change().tail(10).std() if n >= 11 else np.nan
        vol_std_long = close.pct_change().iloc[-30:-10].std() if n >= 31 else np.nan
        volatility_ratio = vol_std_short / vol_std_long if pd.notna(vol_std_short) and pd.notna(vol_std_long) and vol_std_long > 0 else np.nan
        base_high = high.tail(60).max() if n >= 60 else np.nan
        base_depth = (base_high / low.tail(60).min() - 1) * 100 if n >= 60 and low.tail(60).min() > 0 else np.nan
        base_duration = int((close.tail(60) >= base_high * .90).sum()) if n >= 60 else pd.NA
        high20 = high.iloc[-21:-1].max() if n >= 21 else np.nan
        distance_high20 = (last / high20 - 1) * 100 if pd.notna(high20) and high20 > 0 else np.nan
        recent_volume = g["VOLUME"].tail(10).mean() if n >= 10 else np.nan
        prior_volume = g["VOLUME"].iloc[-20:-10].mean() if n >= 20 else np.nan
        volume_contracting = pd.notna(recent_volume) and pd.notna(prior_volume) and prior_volume > 0 and recent_volume < prior_volume
        vcp = (pd.notna(ranges[5]) and pd.notna(ranges[10]) and pd.notna(ranges[20]) and
               ranges[5] <= ranges[10] * .80 and ranges[10] <= ranges[20] * .80 and
               pd.notna(vol_std_short) and pd.notna(vol_std_long) and vol_std_short < vol_std_long and
               volume_contracting and n >= 60 and last >= high.tail(60).max() * .90)
        flag("VCP_CANDIDATE", vcp, n >= 60)
        if n >= 40:
            lows_higher = low.tail(20).min() > low.iloc[-40:-20].min()
            high_now, high_prior = high.tail(20).max(), high.iloc[-40:-20].max()
            similar_highs = abs(high_now / high_prior - 1) <= .08 if high_prior > 0 else False
            flag("HIGHER_LOWS_SIMILAR_HIGHS", lows_higher and similar_highs, True)
        else:
            flag("HIGHER_LOWS_SIMILAR_HIGHS", False, False)
        # Broad pattern proxies are deliberately named candidates and expose history limits.
        cup = n >= 126 and (high.tail(126).max() > last * 1.08) and (last >= high.tail(126).max() * .88) and (last <= high.tail(126).max() * .98)
        flag("CUP_HANDLE_CANDIDATE", cup, n >= 126)
        prior_move = close.iloc[-30] / close.iloc[-50] - 1 if n >= 50 else np.nan
        flag("BULLISH_FLAG_CANDIDATE", pd.notna(prior_move) and prior_move >= .15 and pd.notna(ranges[10]) and ranges[10] <= 8, n >= 50)
        weekly_window = 20 if timeframe == "DAILY" else 10 if timeframe == "WEEKLY" else None
        monthly_window = 126 if timeframe == "DAILY" else 26 if timeframe == "WEEKLY" else 3
        flag("WEEKLY_BREAKOUT_PREPARATION",
             pd.notna(ranges[weekly_window]) and ranges[weekly_window] <= 12 and last >= high.tail(weekly_window).max() * .95 if weekly_window else False,
             n >= weekly_window if weekly_window else False)
        flag("MONTHLY_BREAKOUT_PREPARATION",
             pd.notna(ranges[monthly_window]) and ranges[monthly_window] <= 20 and last >= high.tail(monthly_window).max() * .95,
             n >= monthly_window)
        # Extended base and consolidation-with-improving-RS are calculated below with explicit history.
        flag("EXTENDED_BASE_BREAKOUT", n >= 504 and last >= high.tail(100).max() * .98, n >= 504)
        rsrow = rs_latest.get(listing, {})
        rs30 = rsrow.get("RS_30S_PP", np.nan); rs30_change = rsrow.get("RS_IMPROVEMENT_30S_PP", np.nan)
        flag("EARLY_RS_IMPROVEMENT", pd.notna(rs30) and pd.notna(rs30_change) and rs30 < 0 and rs30_change > 0, pd.notna(rs30) and pd.notna(rs30_change))
        flag("RS_UP_PRICE_CONSOLIDATION", pd.notna(rs30_change) and rs30_change > 0 and pd.notna(ranges[20]) and ranges[20] <= 12, n >= 20 and pd.notna(rs30_change))
        flag("20EMA_HOLDING_UPTREND", n >= 50 and pd.notna(ema50) and ema20 > ema50 and abs(dist20) <= 3, n >= 50)
        support = market_scores.get(as_of_date.date().isoformat(), np.nan)
        available_score = []
        score_parts = {}
        score_parts["RS"] = float(max(0, min(100, 50 + (float(rs30) if pd.notna(rs30) else 0) * 2))) if pd.notna(rs30) else np.nan
        score_parts["TREND"] = 100.0 if flags["EMA_BULLISH_ALIGNMENT"] == "YES" else 0.0 if flags["EMA_BULLISH_ALIGNMENT"] == "NO" else np.nan
        score_parts["CONSOLIDATION"] = 100.0 if flags["VCP_CANDIDATE"] == "YES" or flags["TIGHT_CONSOLIDATION"] == "YES" else 0.0 if flags["TIGHT_CONSOLIDATION"] == "NO" else np.nan
        score_parts["VOLATILITY"] = 100.0 if pd.notna(vol_std_short) and pd.notna(vol_std_long) and vol_std_short < vol_std_long else 0.0 if pd.notna(vol_std_short) and pd.notna(vol_std_long) else np.nan
        score_parts["VOLUME"] = 100.0 if pd.notna(volume_ratio) and volume_ratio < 1 else 0.0 if pd.notna(volume_ratio) else np.nan
        proximity = (last / high20) if pd.notna(high20) and high20 > 0 else np.nan
        score_parts["BREAKOUT_PROXIMITY"] = max(0, min(100, 100 - abs(1 - proximity) * 1000)) if pd.notna(proximity) else np.nan
        score_parts["MARKET_SUPPORT"] = support
        sector_support = np.nan
        if rsrow.get("SECTOR_ID") not in (None, "", NA) and sector_mappings and not active_sector_scores.empty:
            sid = str(rsrow.get("SECTOR_ID")); asof = pd.Timestamp(as_of_date)
            matches = [m["benchmark"] for m in sector_mappings if m["group"] == sid and m["from"] <= asof
                       and (pd.isna(m["to"]) or m["to"] >= asof)]
            match = active_sector_scores[(active_sector_scores["AS_OF_DATE"].astype(str).eq(asof.date().isoformat())) &
                                         active_sector_scores["INDEX"].astype(str).isin(matches)]
            if len(match) == 1:
                sector_support = pd.to_numeric(pd.Series([match.iloc[0]["V2_SCORE"]]), errors="coerce").iloc[0]
        score_parts["SECTOR_SUPPORT"] = sector_support
        weights = {"RS": 20, "TREND": 20, "CONSOLIDATION": 15, "VOLATILITY": 10,
                   "VOLUME": 10, "BREAKOUT_PROXIMITY": 10, "MARKET_SUPPORT": 10, "SECTOR_SUPPORT": 5}
        coverage = sum(weights[k] for k, v in score_parts.items() if pd.notna(v))
        score = sum(weights[k] * v for k, v in score_parts.items() if pd.notna(v)) / coverage if coverage else pd.NA
        if pd.notna(dist20) and dist20 > 15:
            opportunity = "EXTENDED"
        elif n >= 22 and pd.notna(high20) and last > high20 and pd.notna(volume_ratio) and volume_ratio >= 1.5:
            opportunity = "BREAKOUT"
        elif pd.notna(proximity) and proximity >= .97 and (flags["VCP_CANDIDATE"] == "YES" or flags["TIGHT_CONSOLIDATION"] == "YES"):
            opportunity = "NEAR BREAKOUT"
        elif flags["EMA_BULLISH_ALIGNMENT"] == "NO" and flags["ABOVE_200DMA"] == "NO":
            opportunity = "FAILED SETUP"
        elif pd.notna(score) and score >= 65:
            opportunity = "DEVELOPING"
        elif pd.notna(score) and score >= 40:
            opportunity = "EARLY WATCH"
        else:
            opportunity = NA
        if stale:
            score_parts = {key: np.nan for key in score_parts}
            coverage, score, opportunity = 0, pd.NA, NA
            flags = {name: "MISSING EXACT-DATE PRICE" for name in PATTERNS}
        base = g.iloc[-1]
        record = {"TIMEFRAME": timeframe, "AS_OF_DATE": as_of_date.date().isoformat(), "SECURITY_ID": base["SECURITY_ID"],
                  "LISTING_ID": listing, "ISIN": base["ISIN"], "EXCHANGE": base["EXCHANGE"],
                  "LISTING_SEGMENT": base["LISTING_SEGMENT"], "SYMBOL": base["SYMBOL"], "SERIES": base["SERIES"],
                  "CLOSE": last, "EMA_9": emas[9].iloc[-1], "EMA_20": ema20, "EMA_50": ema50,
                  "EMA_200": ema200, "DISTANCE_EMA20_PCT": dist20, "DISTANCE_EMA50_PCT": dist50,
                  "DISTANCE_EMA200_PCT": dist200, "AVG_VOLUME_20S": vol20,
                  "VOLUME_VS_AVG20_PCT": (volume_ratio - 1) * 100 if pd.notna(volume_ratio) else pd.NA,
                  "HIGH_52W": high.tail(252).max() if n >= 252 else pd.NA,
                  "LOW_52W": low.tail(252).min() if n >= 252 else pd.NA,
                  "BASE_DEPTH_60S_PCT": base_depth, "RANGE_5S_PCT": ranges[5], "RANGE_10S_PCT": ranges[10],
                  "RANGE_20S_PCT": ranges[20], "RANGE_40S_PCT": ranges[40], "RANGE_60S_PCT": ranges[60],
                  "VOLATILITY_CONTRACTION_RATIO": volatility_ratio, "BASE_DURATION_SESSIONS": base_duration,
                  "DISTANCE_FROM_20D_HIGH_PCT": distance_high20,
                  "PRICE_STATUS": "MISSING EXACT-DATE PRICE" if stale else "AVAILABLE" if n else "NOT AVAILABLE",
                  "RS_STATUS": rsrow.get("RS_STATUS_30S", "NOT AVAILABLE"),
                  "PATTERN_STATUS": "AVAILABLE" if n >= 40 else "INSUFFICIENT HISTORY",
                  **{k + "_STATUS": v for k, v in flags.items()},
                  **{k + "_SCORE": v for k, v in score_parts.items()},
                  "OPPORTUNITY_SCORE": score, "SCORE_COVERAGE_PCT": coverage,
                  "SCORE_STATUS": "NOT AVAILABLE" if not coverage else "ACTIVE" if coverage == 100 else "PROVISIONAL",
                  "OPPORTUNITY_CLASSIFICATION": opportunity, "CALCULATION_VERSION": "stock-discovery-v1"}
        records.append(record)
    return pd.DataFrame(records, columns=TECH_COLUMNS)


def resample_completed_prices(prices, timeframe):
    """Aggregate daily Main Board prices into completed weekly/monthly candles.

    The current week/month is excluded until its calendar period has ended.
    This is deliberately conservative around exchange holidays: it never
    treats an unfinished period as a completed candle.
    """
    p = _clean_prices(prices)
    frequency = {"WEEKLY": "W-FRI", "MONTHLY": "M"}.get(str(timeframe).upper())
    if frequency is None:
        raise ValueError("timeframe must be WEEKLY or MONTHLY")
    if p.empty:
        return p
    as_of = p["TRADE_DATE"].max().normalize()
    p = p.copy()
    p["_PERIOD"] = p["TRADE_DATE"].dt.to_period(frequency)
    rows = []
    identity = [c for c in PRICE_COLUMNS if c not in {
        "TRADE_DATE", "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME",
        "PRICE_ADJUSTMENT_STATUS", "PRICE_SOURCE"
    }]
    for _, group in p.groupby(["LISTING_ID", "_PERIOD"], sort=True):
        period = group["_PERIOD"].iloc[0]
        if period.end_time.normalize() > as_of:
            continue
        group = group.sort_values("TRADE_DATE")
        row = {column: group[column].iloc[0] for column in identity}
        row.update({
            "TRADE_DATE": group["TRADE_DATE"].max(),
            "OPEN": group["OPEN"].iloc[0],
            "HIGH": group["HIGH"].max(),
            "LOW": group["LOW"].min(),
            "CLOSE": group["CLOSE"].iloc[-1],
            "VOLUME": group["VOLUME"].sum(min_count=1),
            "PRICE_ADJUSTMENT_STATUS": (
                group["PRICE_ADJUSTMENT_STATUS"].iloc[0]
                if group["PRICE_ADJUSTMENT_STATUS"].nunique(dropna=False) == 1
                else "MIXED"
            ),
            "PRICE_SOURCE": group["PRICE_SOURCE"].iloc[0],
        })
        rows.append(row)
    return pd.DataFrame(rows, columns=PRICE_COLUMNS).sort_values(
        ["LISTING_ID", "TRADE_DATE"]
    ).reset_index(drop=True) if rows else pd.DataFrame(columns=PRICE_COLUMNS)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prices", default=str(PRICE_FILE)); ap.add_argument("--indices", default=str(INDEX_FILE))
    ap.add_argument("--calendar", default=str(CALENDAR_FILE)); ap.add_argument("--daily-out", default=str(DAILY_OUT))
    ap.add_argument("--weekly-out", default=str(WEEKLY_OUT)); ap.add_argument("--monthly-out", default=str(MONTHLY_OUT))
    ap.add_argument("--technical-out", default=str(TECH_OUT)); args = ap.parse_args()
    out_paths = [args.daily_out, args.weekly_out, args.monthly_out, args.technical_out]
    for path in out_paths:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    if not Path(args.prices).exists() or not Path(args.indices).exists():
        pd.DataFrame(columns=DAILY_COLUMNS).to_csv(args.daily_out, index=False)
        pd.DataFrame(columns=PERIOD_COLUMNS).to_csv(args.weekly_out, index=False)
        pd.DataFrame(columns=PERIOD_COLUMNS).to_csv(args.monthly_out, index=False)
        pd.DataFrame(columns=TECH_COLUMNS).to_csv(args.technical_out, index=False)
        from scripts.phase4_discovery_views import build_sector_led_view, build_zero_crossover_view
        build_sector_led_view(pd.DataFrame(), pd.DataFrame(), pd.DataFrame()).to_csv(
            DATA / "phase4_sector_led_stocks.csv", index=False)
        build_zero_crossover_view(pd.DataFrame(), pd.DataFrame(), pd.DataFrame()).to_csv(
            DATA / "phase4_rs_zero_crossovers.csv", index=False)
        print("Stock discovery is NOT AVAILABLE: verified normalized price store is missing.")
        return 0
    prices = pd.read_parquet(args.prices); indices = pd.read_csv(args.indices)
    daily = calculate_daily_rs(prices, indices)
    calendar = pd.read_csv(args.calendar) if Path(args.calendar).exists() else None
    weekly = calculate_period_rs(prices, indices, calendar, "WEEKLY")
    monthly = calculate_period_rs(prices, indices, calendar, "MONTHLY")
    classifications = pd.read_csv(CLASSIFICATION_FILE) if CLASSIFICATION_FILE.exists() else None
    daily = apply_verified_classification(daily, classifications)
    weekly = apply_verified_classification(weekly, classifications)
    monthly = apply_verified_classification(monthly, classifications)
    environment_path = DATA / "market_environment_history.csv"
    environment = pd.read_csv(environment_path) if environment_path.exists() else None
    daily_technical = calculate_technical_setups(prices, daily, environment, timeframe="DAILY")
    weekly_prices = resample_completed_prices(prices, "WEEKLY")
    monthly_prices = resample_completed_prices(prices, "MONTHLY")
    weekly_technical = calculate_technical_setups(
        weekly_prices, None, environment, timeframe="WEEKLY",
        analysis_as_of=weekly_prices["TRADE_DATE"].max() if not weekly_prices.empty else None
    )
    monthly_technical = calculate_technical_setups(
        monthly_prices, None, environment, timeframe="MONTHLY",
        analysis_as_of=monthly_prices["TRADE_DATE"].max() if not monthly_prices.empty else None
    )
    technical = pd.concat([daily_technical, weekly_technical, monthly_technical], ignore_index=True)
    daily.to_csv(args.daily_out, index=False); weekly.to_csv(args.weekly_out, index=False)
    monthly.to_csv(args.monthly_out, index=False); technical.to_csv(args.technical_out, index=False)
    from scripts.phase4_discovery_views import build_sector_led_view, build_zero_crossover_view
    sector_history_path = DATA / "sector_index_rotation_history.csv"
    benchmark_mapping_path = DATA / "reference" / "group_benchmark_mapping.csv"
    sector_history = pd.read_csv(sector_history_path) if sector_history_path.exists() else pd.DataFrame()
    benchmark_mapping = pd.read_csv(benchmark_mapping_path) if benchmark_mapping_path.exists() else pd.DataFrame()
    security_master = pd.read_csv(DATA / "reference" / "security_master.csv") if (DATA / "reference" / "security_master.csv").exists() else pd.DataFrame()
    build_sector_led_view(daily, sector_history, benchmark_mapping, security_master).to_csv(
        DATA / "phase4_sector_led_stocks.csv", index=False)
    build_zero_crossover_view(weekly, monthly, daily, security_master).to_csv(
        DATA / "phase4_rs_zero_crossovers.csv", index=False)
    print(f"Stock RS daily/weekly/monthly rows: {len(daily)}/{len(weekly)}/{len(monthly)}")
    print(f"Daily/weekly/monthly technical rows: {len(daily_technical)}/{len(weekly_technical)}/{len(monthly_technical)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
