#!/usr/bin/env python3
"""Build a deduplicated alert-ready CSV from available verified research outputs."""
import argparse
import hashlib
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "research_alerts_history.csv"
ALERT_COLUMNS = ["ALERT_ID", "ALERT_DATE", "SECURITY_ID", "LISTING_ID", "SYMBOL", "EXCHANGE",
                 "LISTING_SEGMENT", "ALERT_TYPE", "ALERT_STATUS", "DETAIL", "SOURCE_STATUS"]


def _alert(rows, date, security, listing, symbol, exchange, segment, kind, detail, status="AVAILABLE"):
    key = "|".join(map(str, (date, security, listing, kind, detail)))
    rows.append({"ALERT_ID": hashlib.sha256(key.encode("utf-8")).hexdigest()[:20],
                 "ALERT_DATE": str(date), "SECURITY_ID": security, "LISTING_ID": listing,
                 "SYMBOL": symbol, "EXCHANGE": exchange, "LISTING_SEGMENT": segment,
                 "ALERT_TYPE": kind, "ALERT_STATUS": status, "DETAIL": detail,
                 "SOURCE_STATUS": "VERIFIED INPUT"})


def build_alerts(daily=None, weekly=None, monthly=None, technical=None, fundamentals=None, events=None):
    rows = []
    def scan(frame, kind):
        if frame is None or frame.empty:
            return
        for row in frame.to_dict("records"):
            segment = str(row.get("LISTING_SEGMENT", "")).strip().upper()
            if segment and segment != "MAIN_BOARD":
                continue
            if kind in {"WEEKLY_RS_CROSSOVER", "MONTHLY_RS_CROSSOVER"}:
                direction = row.get("CROSSOVER_DIRECTION")
                if direction not in {"CROSSED ABOVE ZERO", "CROSSED BELOW ZERO"}:
                    continue
                detail = f"{direction}; RS={row.get('RS_CLOSE_PP')} pp; streak={row.get('CONSECUTIVE_PERIODS_ABOVE_ZERO')}"
            elif kind == "DAILY_RS_IMPROVEMENT":
                if row.get("RS_CROSSOVER_30S_DIRECTION") in {"CROSSED ABOVE ZERO", "CROSSED BELOW ZERO"}:
                    detail = f"{row.get('RS_CROSSOVER_30S_DIRECTION')}; RS={row.get('RS_30S_PP')} pp"
                    _alert(rows, row.get("AS_OF_DATE"), row.get("SECURITY_ID"), row.get("LISTING_ID"),
                           row.get("SYMBOL"), row.get("EXCHANGE"), row.get("LISTING_SEGMENT"),
                           "DAILY_RS_CROSSOVER", detail)
                if row.get("RS_IMPROVEMENT_STATUS") != "AVAILABLE" or pd.to_numeric(pd.Series([row.get("RS_IMPROVEMENT_30S_PP")]), errors="coerce").iloc[0] <= 0:
                    continue
                detail = f"30-session RS improvement={row.get('RS_IMPROVEMENT_30S_PP')} pp"
            elif kind == "TECHNICAL_SETUP":
                label = row.get("OPPORTUNITY_CLASSIFICATION")
                if label not in {"NEAR BREAKOUT", "BREAKOUT", "EARLY WATCH", "DEVELOPING"}:
                    continue
                detail = f"{label}; score={row.get('OPPORTUNITY_SCORE')}; coverage={row.get('SCORE_COVERAGE_PCT')}%"
            elif kind == "FUNDAMENTAL_ACCELERATION":
                if row.get("SCORE_STATUS") != "ACTIVE" or row.get("GROWTH_SCORE") in (None, "", "NOT AVAILABLE"):
                    continue
                detail = f"Verified fundamental score={row.get('FUNDAMENTAL_SCORE')}"
            else:
                return
            _alert(rows, row.get("AS_OF_DATE"), row.get("SECURITY_ID"), row.get("LISTING_ID"),
                   row.get("SYMBOL"), row.get("EXCHANGE"), row.get("LISTING_SEGMENT"), kind, detail)
    scan(daily, "DAILY_RS_IMPROVEMENT")
    scan(weekly, "WEEKLY_RS_CROSSOVER")
    scan(monthly, "MONTHLY_RS_CROSSOVER")
    scan(technical, "TECHNICAL_SETUP")
    if technical is not None and not technical.empty:
        pattern_alerts = {"VCP_CANDIDATE_STATUS": "VCP_DEVELOPMENT", "NEAR_20EMA_PULLBACK_STATUS": "EMA_PULLBACK",
                          "EMA_20_50_CROSS_RECENT_STATUS": "EMA_CROSSOVER",
                          "WEEKLY_BREAKOUT_PREPARATION_STATUS": "WEEKLY_BREAKOUT_PREPARATION",
                          "MONTHLY_BREAKOUT_PREPARATION_STATUS": "MONTHLY_BREAKOUT_PREPARATION"}
        for row in technical.to_dict("records"):
            for field, kind in pattern_alerts.items():
                if row.get(field) == "YES":
                    _alert(rows, row.get("AS_OF_DATE"), row.get("SECURITY_ID"), row.get("LISTING_ID"),
                           row.get("SYMBOL"), row.get("EXCHANGE"), row.get("LISTING_SEGMENT"), kind,
                           f"{field.removesuffix('_STATUS')} detected; research candidate only")
    if fundamentals is not None and not fundamentals.empty:
        f = fundamentals.sort_values(["SECURITY_ID", "AS_OF_DATE"])
        for security, group in f.groupby("SECURITY_ID"):
            previous = None
            for row in group.to_dict("records"):
                score = pd.to_numeric(pd.Series([row.get("FUNDAMENTAL_SCORE")]), errors="coerce").iloc[0]
                if (previous is not None and row.get("SCORE_STATUS") == "ACTIVE" and pd.notna(score)
                        and pd.notna(previous) and score > previous):
                    _alert(rows, row.get("AS_OF_DATE"), security, "NOT AVAILABLE", "NOT AVAILABLE",
                           "NOT AVAILABLE", "NOT AVAILABLE", "FUNDAMENTAL_ACCELERATION",
                           f"Verified quality score increased to {score}")
                if row.get("SCORE_STATUS") == "ACTIVE" and pd.notna(score):
                    previous = score
    if events is not None and not events.empty:
        required = {"SECURITY_ID", "EVENT_TYPE", "ANNOUNCEMENT_DATE", "SOURCE", "VERIFICATION_STATUS"}
        if required - set(events.columns):
            raise ValueError(f"company events missing columns: {sorted(required - set(events.columns))}")
        event_frame = events.copy()
        event_frame["ANNOUNCEMENT_DATE"] = pd.to_datetime(event_frame["ANNOUNCEMENT_DATE"], errors="coerce")
        event_frame = event_frame[event_frame["VERIFICATION_STATUS"].astype(str).str.upper().eq("VERIFIED") &
                                  event_frame["SOURCE"].notna() & event_frame["ANNOUNCEMENT_DATE"].notna()]
        for row in event_frame.to_dict("records"):
            detail = str(row.get("DETAILS", row.get("EVENT_TYPE")))
            _alert(rows, row["ANNOUNCEMENT_DATE"].date().isoformat(), row["SECURITY_ID"], "NOT AVAILABLE",
                   "NOT AVAILABLE", "NOT AVAILABLE", "NOT AVAILABLE", "VERIFIED_COMPANY_EVENT", detail)
    result = pd.DataFrame(rows, columns=ALERT_COLUMNS)
    if not result.empty:
        result = result.drop_duplicates("ALERT_ID").sort_values(["ALERT_DATE", "ALERT_TYPE", "SYMBOL"], na_position="last")
    return result.reset_index(drop=True)


def _read(path):
    return pd.read_csv(path) if Path(path).exists() else None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name, default in (("daily", DATA / "stock_rs_daily_history.csv"),
                          ("weekly", DATA / "stock_rs_weekly_history.csv"),
                          ("monthly", DATA / "stock_rs_monthly_history.csv"),
                          ("technical", DATA / "stock_discovery_history.csv"),
                          ("fundamentals", DATA / "fundamental_quality_history.csv"),
                          ("events", DATA / "reference" / "company_events.csv")):
        ap.add_argument("--" + name, default=str(default))
    ap.add_argument("--out", default=str(OUT)); args = ap.parse_args()
    result = build_alerts(*[_read(getattr(args, name)) for name in ("daily", "weekly", "monthly", "technical", "fundamentals", "events")])
    Path(args.out).parent.mkdir(parents=True, exist_ok=True); result.to_csv(args.out, index=False)
    print(f"Research alert rows: {len(result)}; output: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
