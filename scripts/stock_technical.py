#!/usr/bin/env python3
"""Technical setup and breakout readiness calculation entry point."""
import argparse
from pathlib import Path
import pandas as pd

try:
    from .stock_discovery import (PRICE_FILE, DAILY_OUT, TECH_OUT, TECH_COLUMNS, CLASSIFICATION_FILE,
                                  CALENDAR_FILE, calculate_technical_setups, apply_verified_classification,
                                  _clean_prices)
except ImportError:
    from stock_discovery import (PRICE_FILE, DAILY_OUT, TECH_OUT, TECH_COLUMNS, CLASSIFICATION_FILE,
                                 CALENDAR_FILE, calculate_technical_setups, apply_verified_classification,
                                 _clean_prices)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prices", default=str(PRICE_FILE)); ap.add_argument("--daily-rs", default=str(DAILY_OUT))
    ap.add_argument("--calendar", default=str(CALENDAR_FILE))
    ap.add_argument("--market", default=str(Path(__file__).resolve().parents[1] / "data" / "market_environment_history.csv"))
    ap.add_argument("--sector-scorecard", default=str(Path(__file__).resolve().parents[1] / "data" / "sector_rotation_scorecard_v2.csv"))
    ap.add_argument("--benchmark-mapping", default=str(Path(__file__).resolve().parents[1] / "data" / "reference" / "group_benchmark_mapping.csv"))
    ap.add_argument("--out", default=str(TECH_OUT)); args = ap.parse_args()
    weekly_out = Path(args.out).with_name("stock_discovery_weekly.csv")
    monthly_out = Path(args.out).with_name("stock_discovery_monthly.csv")
    if Path(args.prices).exists():
        prices = pd.read_parquet(args.prices)
        daily = pd.read_csv(args.daily_rs) if Path(args.daily_rs).exists() else None
        market = pd.read_csv(args.market) if Path(args.market).exists() else None
        sector = pd.read_csv(args.sector_scorecard) if Path(args.sector_scorecard).exists() else None
        mapping = pd.read_csv(args.benchmark_mapping) if Path(args.benchmark_mapping).exists() else None
        result = calculate_technical_setups(prices, daily, market, sector, mapping)
        mappings = pd.read_csv(CLASSIFICATION_FILE) if Path(CLASSIFICATION_FILE).exists() else None
        result = apply_verified_classification(result, mappings)
        weekly_result = pd.DataFrame(columns=TECH_COLUMNS)
        monthly_result = pd.DataFrame(columns=TECH_COLUMNS)
        if Path(args.calendar).exists():
            calendar = pd.read_csv(args.calendar)
            required = {"EXCHANGE", "SESSION_DATE", "SESSION_STATUS", "VERIFICATION_STATUS", "SOURCE"}
            if required - set(calendar.columns):
                raise ValueError(f"weekly technical calendar missing: {sorted(required - set(calendar.columns))}")
            session = calendar.copy()
            session["SESSION_DATE"] = pd.to_datetime(session["SESSION_DATE"], errors="coerce")
            session["EXCHANGE"] = session["EXCHANGE"].astype(str).str.upper().str.strip()
            session["SESSION_STATUS"] = session["SESSION_STATUS"].astype(str).str.upper().str.strip()
            session["VERIFICATION_STATUS"] = session["VERIFICATION_STATUS"].astype(str).str.upper().str.strip()
            session = session[session["SESSION_STATUS"].isin(["OPEN", "SPECIAL_OPEN"]) &
                              session["VERIFICATION_STATUS"].eq("VERIFIED") & session["SOURCE"].notna() &
                              session["SOURCE"].astype(str).str.strip().ne("")]
            if session.duplicated(["EXCHANGE", "SESSION_DATE"], keep=False).any():
                raise ValueError("Duplicate verified exchange calendar sessions")
            as_of = pd.to_datetime(daily["AS_OF_DATE"], errors="coerce").max() if daily is not None and not daily.empty else pd.to_datetime(prices["TRADE_DATE"], errors="coerce").max()
            clean = _clean_prices(prices)
            weekly_frames = []
            for exchange in ("NSE", "BSE"):
                exchange_cal = session[session["EXCHANGE"].eq(exchange)].copy()
                if exchange_cal.empty:
                    continue
                calendar_coverage_through = exchange_cal["SESSION_DATE"].max()
                exchange_cal["PERIOD"] = exchange_cal["SESSION_DATE"].dt.to_period("W-SUN")
                samples = []
                completed_dates = []
                for _, group in exchange_cal.groupby("PERIOD"):
                    if calendar_coverage_through < group["PERIOD"].iloc[0].end_time.normalize():
                        continue
                    period_end = group["SESSION_DATE"].max()
                    if group["SESSION_DATE"].min() > as_of or period_end > as_of:
                        continue
                    completed_dates.append(period_end)
                    exact = clean[clean["EXCHANGE"].eq(exchange) & clean["TRADE_DATE"].eq(period_end)]
                    if not exact.empty:
                        samples.append(exact)
                if completed_dates:
                    weekly_prices = pd.concat(samples, ignore_index=True) if samples else clean.iloc[0:0]
                    weekly_result_part = calculate_technical_setups(
                        weekly_prices, None, market, sector, mapping, timeframe="WEEKLY",
                        analysis_as_of=max(completed_dates))
                    weekly_frames.append(apply_verified_classification(weekly_result_part, mappings))
            if weekly_frames:
                weekly_result = pd.concat(weekly_frames, ignore_index=True)
            monthly_frames = []
            for exchange in ("NSE", "BSE"):
                exchange_cal = session[session["EXCHANGE"].eq(exchange)].copy()
                if exchange_cal.empty:
                    continue
                calendar_coverage_through = exchange_cal["SESSION_DATE"].max()
                exchange_cal["PERIOD"] = exchange_cal["SESSION_DATE"].dt.to_period("M")
                samples = []
                completed_dates = []
                for _, group in exchange_cal.groupby("PERIOD"):
                    if calendar_coverage_through < group["PERIOD"].iloc[0].end_time.normalize():
                        continue
                    period_end = group["SESSION_DATE"].max()
                    if group["SESSION_DATE"].min() > as_of or period_end > as_of:
                        continue
                    completed_dates.append(period_end)
                    exact = clean[clean["EXCHANGE"].eq(exchange) & clean["TRADE_DATE"].eq(period_end)]
                    if not exact.empty:
                        samples.append(exact)
                if completed_dates:
                    monthly_prices = pd.concat(samples, ignore_index=True) if samples else clean.iloc[0:0]
                    monthly_part = calculate_technical_setups(
                        monthly_prices, None, market, sector, mapping, timeframe="MONTHLY",
                        analysis_as_of=max(completed_dates))
                    monthly_frames.append(apply_verified_classification(monthly_part, mappings))
            if monthly_frames:
                monthly_result = pd.concat(monthly_frames, ignore_index=True)
        weekly_out.parent.mkdir(parents=True, exist_ok=True)
        weekly_result.to_csv(weekly_out, index=False)
        monthly_out.parent.mkdir(parents=True, exist_ok=True)
        monthly_result.to_csv(monthly_out, index=False)
    else:
        result = pd.DataFrame(columns=TECH_COLUMNS)
        weekly_result = pd.DataFrame(columns=TECH_COLUMNS)
        monthly_result = pd.DataFrame(columns=TECH_COLUMNS)
        print("Technical discovery is NOT AVAILABLE: verified normalized prices are missing.")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True); result.to_csv(args.out, index=False)
    weekly_out.parent.mkdir(parents=True, exist_ok=True); weekly_result.to_csv(weekly_out, index=False)
    monthly_out.parent.mkdir(parents=True, exist_ok=True); monthly_result.to_csv(monthly_out, index=False)
    print(f"Technical discovery rows: {len(result)}; output: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
