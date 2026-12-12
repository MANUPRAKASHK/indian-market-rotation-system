#!/usr/bin/env python3
"""Fail-closed, stage-aware readiness checks for the V1 market pipeline.

The gate distinguishes a usable index-only Stage 3 run from stock calculations
that require a verified normalized price store and reference data. Missing
optional inputs are warnings; unavailable stages are skipped so old valid
outputs are not replaced by header-only CSVs.
"""
import argparse
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REQUIRED_PRICE = {
    "TRADE_DATE", "SECURITY_ID", "LISTING_ID", "EXCHANGE", "LISTING_SEGMENT",
    "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME", "PRICE_ADJUSTMENT_STATUS",
    "PRICE_SOURCE", "VERIFICATION_STATUS",
}
MASTER_REQUIRED = {
    "SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE", "LISTING_SEGMENT",
    "EXCHANGE_SECURITY_CODE", "SYMBOL", "SERIES", "COMPANY_NAME",
    "EFFECTIVE_FROM", "EFFECTIVE_TO", "LISTING_STATUS",
    "VERIFICATION_STATUS", "SOURCE",
}
CALENDAR_REQUIRED = {
    "EXCHANGE", "SESSION_DATE", "SESSION_STATUS", "SOURCE", "VERIFICATION_STATUS"
}
FUNDAMENTAL_REQUIRED = {
    "SECURITY_ID", "PERIOD_END", "PERIOD_TYPE", "PUBLICATION_DATE",
    "SOURCE", "VERIFICATION_STATUS", "CURRENCY_UNIT", "CONSOLIDATION_BASIS",
}


def _read_csv(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _check(name, status, detail, **extra):
    return {"name": name, "status": status, "detail": detail, **extra}


def _git_commit(root):
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return os.environ.get("GITHUB_SHA", "NOT AVAILABLE")


def evaluate_readiness(root=ROOT):
    """Return a JSON-serializable report and stage allow/deny decisions."""
    root = Path(root)
    data = root / "data"
    checks = []
    counts = {"NSE": {"MAIN_BOARD": 0, "SME": 0},
              "BSE": {"MAIN_BOARD": 0, "SME": 0}}
    # Report the existing legacy NSE history explicitly. It is useful data
    # and must be reused, but it is not silently treated as the verified,
    # exchange-aware normalized store required by the newer stock screens.
    legacy_price_rows = 0
    legacy_price_sessions = 0
    legacy_price_start = legacy_price_end = None
    legacy_path = data / "bhav_master.csv"
    if legacy_path.exists():
        try:
            legacy = _read_csv(legacy_path)
            needed = {"DATE", "SYMBOL", "SERIES", "CLOSE"}
            missing = needed - set(legacy.columns)
            if missing:
                raise ValueError("missing columns: " + ", ".join(sorted(missing)))
            legacy["DATE"] = pd.to_datetime(legacy["DATE"], errors="coerce")
            legacy["CLOSE"] = pd.to_numeric(legacy["CLOSE"], errors="coerce")
            legacy = legacy.dropna(subset=["DATE", "SYMBOL", "SERIES", "CLOSE"])
            legacy = legacy[legacy["CLOSE"].gt(0)]
            legacy_price_rows = int(len(legacy))
            legacy_price_sessions = int(legacy["DATE"].nunique())
            if not legacy.empty:
                legacy_price_start = legacy["DATE"].min().date().isoformat()
                legacy_price_end = legacy["DATE"].max().date().isoformat()
            checks.append(_check(
                "legacy_nse_prices", "PASS" if legacy_price_rows else "WARNING",
                f"{legacy_price_rows} legacy NSE rows across {legacy_price_sessions} dates"
                + (f" ({legacy_price_start} to {legacy_price_end})" if legacy_price_rows else ""),
                rows=legacy_price_rows, sessions=legacy_price_sessions,
                start_date=legacy_price_start, end_date=legacy_price_end,
            ))
        except Exception as exc:
            checks.append(_check("legacy_nse_prices", "WARNING",
                                 f"Legacy NSE history could not be measured: {exc}"))

    index_path = data / "index_master.csv"
    index_ok = False
    index_sessions = 0

    if not index_path.exists():
        checks.append(_check("index_history", "FAIL", "data/index_master.csv is missing"))
    else:
        try:
            idx = _read_csv(index_path)
            missing = {"DATE", "INDEX", "CLOSE"} - set(idx.columns)
            if missing:
                raise ValueError("missing columns: " + ", ".join(sorted(missing)))
            idx["DATE"] = pd.to_datetime(idx["DATE"], errors="coerce")
            idx["INDEX"] = idx["INDEX"].astype(str).str.strip()
            idx["CLOSE"] = pd.to_numeric(idx["CLOSE"], errors="coerce")
            idx = idx.dropna(subset=["DATE", "CLOSE"])
            idx = idx[idx["CLOSE"].gt(0)]
            benchmark = idx[idx["INDEX"].eq("Nifty 500")]
            index_sessions = int(benchmark["DATE"].nunique())
            if benchmark.empty:
                checks.append(_check("index_history", "FAIL", "No valid Nifty 500 observations"))
            elif benchmark.duplicated(["DATE"], keep=False).any():
                checks.append(_check("index_history", "FAIL", "Conflicting or duplicate Nifty 500 dates"))
            else:
                index_ok = True
                status = "PASS" if index_sessions >= 253 else "WARNING"
                detail = (f"{index_sessions} distinct Nifty 500 dates; 253+ sessions support all 252-session windows"
                          if index_sessions >= 253 else
                          f"{index_sessions} Nifty 500 dates; long RS windows will remain unavailable until history grows")
                checks.append(_check("index_history", status, detail,
                                     rows=int(len(idx)), benchmark_sessions=index_sessions))
        except Exception as exc:
            checks.append(_check("index_history", "FAIL", f"Cannot validate index_master.csv: {exc}"))

    master_path = data / "reference" / "security_master.csv"
    master_ok = False
    verified_listing_ids = set()
    main_board_master_exchanges = set()
    if not master_path.exists():
        checks.append(_check("security_master", "FAIL", "Verified security master is missing"))
    else:
        try:
            master = _read_csv(master_path)
            missing = MASTER_REQUIRED - set(master.columns)
            if missing:
                raise ValueError("missing columns: " + ", ".join(sorted(missing)))
            for col in ("EXCHANGE", "LISTING_SEGMENT", "VERIFICATION_STATUS"):
                master[col] = master[col].astype(str).str.strip().str.upper()
            if not master["EXCHANGE"].isin(["NSE", "BSE"]).all():
                raise ValueError("EXCHANGE must contain only NSE/BSE")
            if not master["LISTING_SEGMENT"].isin(["MAIN_BOARD", "SME"]).all():
                raise ValueError("LISTING_SEGMENT must contain only MAIN_BOARD/SME")
            if master[["SECURITY_ID", "LISTING_ID", "SOURCE"]].astype(str).apply(
                    lambda c: c.str.strip().eq("").any()).any():
                raise ValueError("blank security/listing identity or source")
            if master.duplicated(["LISTING_ID", "EFFECTIVE_FROM"], keep=False).any():
                raise ValueError("duplicate LISTING_ID/EFFECTIVE_FROM rows")
            master["EFFECTIVE_FROM"] = pd.to_datetime(master["EFFECTIVE_FROM"], errors="coerce")
            master["EFFECTIVE_TO"] = pd.to_datetime(master["EFFECTIVE_TO"], errors="coerce")
            if master["EFFECTIVE_FROM"].isna().any() or master["EFFECTIVE_TO"].lt(
                    master["EFFECTIVE_FROM"]).fillna(False).any():
                raise ValueError("invalid effective date interval")
            if master.groupby("LISTING_ID")["SECURITY_ID"].nunique().gt(1).any():
                raise ValueError("LISTING_ID maps to multiple SECURITY_ID values")
            verified = master[master["VERIFICATION_STATUS"].eq("VERIFIED")]
            verified_listing_ids = set(verified["LISTING_ID"].astype(str))
            main_board_master_exchanges = set(
                verified.loc[verified["LISTING_SEGMENT"].eq("MAIN_BOARD"), "EXCHANGE"]
            )
            for exchange in ("NSE", "BSE"):
                for segment in ("MAIN_BOARD", "SME"):
                    counts[exchange][segment] = int(len(verified[
                        verified["EXCHANGE"].eq(exchange) & verified["LISTING_SEGMENT"].eq(segment)
                    ]))
            master_ok = not verified.empty
            checks.append(_check("security_master", "PASS" if master_ok else "FAIL",
                                 f"{len(verified)} verified listing rows of {len(master)} total",
                                 verified_listing_rows=int(len(verified))))
        except Exception as exc:
            checks.append(_check("security_master", "FAIL", f"Invalid security master: {exc}"))

    calendar_path = data / "reference" / "trading_calendar.csv"
    calendar_ok = False
    verified_calendar = pd.DataFrame()
    if not calendar_path.exists():
        checks.append(_check("trading_calendar", "FAIL", "Verified trading calendar is missing"))
    else:
        try:
            cal = _read_csv(calendar_path)
            missing = CALENDAR_REQUIRED - set(cal.columns)
            if missing:
                raise ValueError("missing columns: " + ", ".join(sorted(missing)))
            cal["EXCHANGE"] = cal["EXCHANGE"].str.strip().str.upper()
            cal["SESSION_STATUS"] = cal["SESSION_STATUS"].str.strip().str.upper()
            cal["VERIFICATION_STATUS"] = cal["VERIFICATION_STATUS"].str.strip().str.upper()
            cal["SESSION_DATE"] = pd.to_datetime(cal["SESSION_DATE"], errors="coerce")
            if cal["SESSION_DATE"].isna().any() or not cal["EXCHANGE"].isin(["NSE", "BSE"]).all():
                raise ValueError("invalid exchange or session date")
            if cal.duplicated(["EXCHANGE", "SESSION_DATE"], keep=False).any():
                raise ValueError("duplicate exchange/session date")
            if cal["SOURCE"].str.strip().eq("").any():
                raise ValueError("blank calendar source")
            allowed_statuses = {"OPEN", "SPECIAL_OPEN", "HOLIDAY", "CANCELLED", "UNKNOWN"}
            if not cal["SESSION_STATUS"].isin(allowed_statuses).all():
                raise ValueError("unsupported SESSION_STATUS")
            verified_sessions = cal[
                cal["VERIFICATION_STATUS"].eq("VERIFIED") &
                cal["SESSION_STATUS"].isin(["OPEN", "SPECIAL_OPEN"])
            ]
            verified_calendar = verified_sessions.copy()
            exchanges = set(verified_sessions["EXCHANGE"])
            unknown_calendar_rows = cal[
                cal["SESSION_STATUS"].eq("UNKNOWN") |
                ~cal["VERIFICATION_STATUS"].eq("VERIFIED")
            ]
            calendar_ok = exchanges == {"NSE", "BSE"} and unknown_calendar_rows.empty
            detail = (f"{len(verified_sessions)} verified open sessions; exchanges present: {sorted(exchanges)}; "
                      f"unresolved calendar dates: {len(unknown_calendar_rows)}")
            checks.append(_check("trading_calendar", "PASS" if calendar_ok else "FAIL", detail,
                                 verified_open_sessions=int(len(verified_sessions)),
                                 unresolved_calendar_dates=int(len(unknown_calendar_rows))))
        except Exception as exc:
            checks.append(_check("trading_calendar", "FAIL", f"Invalid trading calendar: {exc}"))

    price_path = data / "normalized" / "security_prices.parquet"
    price_ok = False
    price_rows = 0
    price_min = price_max = None
    main_board_price_exchanges = set()
    if not price_path.exists():
        checks.append(_check("normalized_prices", "FAIL", "Normalized Parquet price store is missing"))
    else:
        try:
            prices = pd.read_parquet(price_path)
            missing = REQUIRED_PRICE - set(prices.columns)
            if missing:
                raise ValueError("missing columns: " + ", ".join(sorted(missing)))
            price_rows = int(len(prices))
            if prices.empty:
                raise ValueError("normalized price store is empty")
            prices["TRADE_DATE"] = pd.to_datetime(prices["TRADE_DATE"], errors="coerce")
            prices["CLOSE"] = pd.to_numeric(prices["CLOSE"], errors="coerce")
            for col in ("EXCHANGE", "LISTING_SEGMENT", "VERIFICATION_STATUS", "PRICE_ADJUSTMENT_STATUS"):
                prices[col] = prices[col].astype(str).str.strip().str.upper()
            if prices["TRADE_DATE"].isna().any() or prices["CLOSE"].isna().any() or prices["CLOSE"].le(0).any():
                raise ValueError("invalid trade date or non-positive/missing close")
            if not prices["EXCHANGE"].isin(["NSE", "BSE"]).all():
                raise ValueError("unknown exchange in normalized prices")
            if not prices["LISTING_SEGMENT"].isin(["MAIN_BOARD", "SME"]).all():
                raise ValueError("unknown listing segment in normalized prices")
            if not prices["VERIFICATION_STATUS"].eq("VERIFIED").all():
                raise ValueError("normalized store contains unverified price rows")
            if prices["LISTING_ID"].astype(str).str.strip().eq("").any() or prices["SECURITY_ID"].astype(str).str.strip().eq("").any():
                raise ValueError("blank security/listing identity")
            if prices.duplicated(["TRADE_DATE", "LISTING_ID"], keep=False).any():
                raise ValueError("duplicate TRADE_DATE/LISTING_ID observations")
            if master_ok:
                if not set(prices["LISTING_ID"].astype(str)).issubset(verified_listing_ids):
                    raise ValueError("price rows contain listing IDs absent from verified security master")
                verified_master = master[master["VERIFICATION_STATUS"].eq("VERIFIED")][
                    ["LISTING_ID", "SECURITY_ID", "EXCHANGE", "LISTING_SEGMENT", "EFFECTIVE_FROM", "EFFECTIVE_TO"]
                ].copy()
                price_keys = prices[["TRADE_DATE", "SECURITY_ID", "LISTING_ID", "EXCHANGE", "LISTING_SEGMENT"]].copy()
                price_keys["_PRICE_ROW"] = range(len(price_keys))
                joined = price_keys.merge(
                    verified_master, on="LISTING_ID", how="left", suffixes=("_PRICE", "_MASTER")
                )
                active = (
                    joined["EFFECTIVE_FROM"].notna() &
                    joined["TRADE_DATE"].ge(joined["EFFECTIVE_FROM"]) &
                    (joined["EFFECTIVE_TO"].isna() | joined["TRADE_DATE"].lt(joined["EFFECTIVE_TO"])) &
                    joined["SECURITY_ID_PRICE"].eq(joined["SECURITY_ID_MASTER"]) &
                    joined["EXCHANGE_PRICE"].eq(joined["EXCHANGE_MASTER"]) &
                    joined["LISTING_SEGMENT_PRICE"].eq(joined["LISTING_SEGMENT_MASTER"])
                )
                if not active.groupby(joined["_PRICE_ROW"]).any().reindex(range(len(price_keys)), fill_value=False).all():
                    raise ValueError("price rows do not match a verified effective-dated listing identity")
            allowed_adjustment = {"ADJUSTED", "UNADJUSTED"}
            if not set(prices["PRICE_ADJUSTMENT_STATUS"]).issubset(allowed_adjustment):
                raise ValueError("price adjustment basis is unknown, mixed or unverified")
            if prices["PRICE_SOURCE"].astype(str).str.strip().eq("").any():
                raise ValueError("price source provenance is blank")
            if prices.groupby("LISTING_ID")["EXCHANGE"].nunique().gt(1).any():
                raise ValueError("LISTING_ID maps to multiple exchanges")
            main_board_price_exchanges = set(
                prices.loc[prices["LISTING_SEGMENT"].eq("MAIN_BOARD"), "EXCHANGE"]
            )
            price_min = prices["TRADE_DATE"].min().date().isoformat()
            price_max = prices["TRADE_DATE"].max().date().isoformat()
            price_ok = True
            if calendar_ok:
                for exchange in ("NSE", "BSE"):
                    exchange_prices = prices.loc[prices["EXCHANGE"].eq(exchange), "TRADE_DATE"]
                    exchange_sessions = verified_calendar.loc[
                        verified_calendar["EXCHANGE"].eq(exchange), "SESSION_DATE"
                    ]
                    if not exchange_prices.empty and (
                        exchange_sessions.empty or exchange_sessions.min() > exchange_prices.min()
                        or exchange_sessions.max() < exchange_prices.max()
                    ):
                        calendar_ok = False
                        checks.append(_check(
                            "calendar_price_coverage_" + exchange, "FAIL",
                            f"Verified {exchange} calendar does not cover normalized price range "
                            f"{exchange_prices.min().date()} to {exchange_prices.max().date()}"
                        ))
            checks.append(_check("normalized_prices", "PASS", f"{price_rows} verified rows from {price_min} to {price_max}",
                                 rows=price_rows, start_date=price_min, end_date=price_max))
        except Exception as exc:
            checks.append(_check("normalized_prices", "FAIL", f"Invalid normalized price store: {exc}",
                                 rows=price_rows))

    fundamental_path = data / "reference" / "fundamental_observations.csv"
    fundamental_ok = False
    if not fundamental_path.exists():
        checks.append(_check("fundamentals", "WARNING", "Point-in-time fundamental observations are not supplied"))
    else:
        try:
            fundamentals = _read_csv(fundamental_path)
            missing = FUNDAMENTAL_REQUIRED - set(fundamentals.columns)
            if missing:
                raise ValueError("missing columns: " + ", ".join(sorted(missing)))
            fundamentals["VERIFICATION_STATUS"] = fundamentals["VERIFICATION_STATUS"].str.strip().str.upper()
            fundamentals["CONSOLIDATION_BASIS"] = fundamentals["CONSOLIDATION_BASIS"].str.strip().str.upper()
            fundamentals["CURRENCY_UNIT"] = fundamentals["CURRENCY_UNIT"].str.strip()
            if not fundamentals["CONSOLIDATION_BASIS"].isin(["STANDALONE", "CONSOLIDATED"]).all():
                raise ValueError("CONSOLIDATION_BASIS must be STANDALONE or CONSOLIDATED")
            if fundamentals["CURRENCY_UNIT"].eq("").any():
                raise ValueError("CURRENCY_UNIT must be populated for every observation")
            fundamentals = fundamentals[
                fundamentals["VERIFICATION_STATUS"].eq("VERIFIED") &
                fundamentals["SOURCE"].str.strip().ne("")
            ]
            fundamental_ok = not fundamentals.empty
            checks.append(_check("fundamentals", "PASS" if fundamental_ok else "WARNING",
                                 f"{len(fundamentals)} verified, sourced observations"))
        except Exception as exc:
            checks.append(_check("fundamentals", "WARNING", f"Fundamentals unavailable: {exc}"))

    stage3_ready = index_ok and index_sessions >= 22
    if index_ok and index_sessions < 22:
        checks.append(_check("stage3_minimum_history", "FAIL",
                             f"Only {index_sessions} Nifty 500 sessions; at least 22 are required to calculate one 21-session RS window"))
    both_exchange_master = main_board_master_exchanges == {"NSE", "BSE"}
    both_exchange_prices = main_board_price_exchanges == {"NSE", "BSE"}
    stage4_ready = (stage3_ready and master_ok and calendar_ok and price_ok and
                    both_exchange_master and both_exchange_prices)
    stage5_ready = (fundamental_ok and stage3_ready and master_ok and calendar_ok and price_ok and
                    both_exchange_master and both_exchange_prices)
    alerts_ready = stage4_ready
    if not master_ok:
        checks.append(_check("stage4_dependencies", "WARNING", "Stage 4 is skipped until verified security master rows are supplied"))
    if master_ok and not both_exchange_master:
        checks.append(_check("both_exchange_master", "WARNING", "NSE and BSE Main Board verified listings are both required for the complete V1 universe"))
    if price_ok and not both_exchange_prices:
        checks.append(_check("both_exchange_prices", "WARNING", "NSE and BSE Main Board verified price history are both required for Phase 4"))
    if not calendar_ok:
        checks.append(_check("stage4_calendar_dependency", "WARNING", "Stage 4 is skipped until verified NSE and BSE calendars are supplied"))
    if not price_ok:
        checks.append(_check("stage4_price_dependency", "WARNING", "Stage 4 is skipped; existing stock-RS and technical outputs will be preserved"))
    if not fundamental_ok:
        checks.append(_check("stage5_dependency", "WARNING", "Stage 5 is skipped; existing fundamental output will be preserved"))

    failures = [c for c in checks if c["status"] == "FAIL"]
    if not stage3_ready:
        overall = "BLOCKED"
    elif failures:
        overall = "READY_WITH_LIMITATIONS"
    elif stage4_ready and stage5_ready:
        overall = "READY"
    else:
        overall = "READY_WITH_LIMITATIONS"

    # Present readiness in the user's five-phase project structure while
    # preserving the existing stage_permissions keys consumed by Actions.
    # Phase 1 is complete only when both exchanges have verified Main Board
    # reference listings and historical prices. NSE-only data can still power
    # a clearly partial Stage 4 run, but cannot be called a complete foundation.
    phase1_ready = bool(
        master_ok and calendar_ok and price_ok and
        main_board_master_exchanges == {"NSE", "BSE"} and
        main_board_price_exchanges == {"NSE", "BSE"}
    )
    phase_status = {
        "phase1_data_foundation": "READY" if phase1_ready else "INCOMPLETE",
        "phase2_market_overview": "READY" if stage3_ready else "BLOCKED",
        "phase3_sector_rotation": "READY" if stage3_ready else "BLOCKED",
        "phase4_stock_discovery": "READY" if stage4_ready else "WAITING_FOR_VERIFIED_STOCK_DATA",
        "phase5_fundamental_analysis": "READY" if stage5_ready else "WAITING_FOR_VERIFIED_FUNDAMENTALS",
    }

    return {
        "project_phases": phase_status,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": _git_commit(root),
        "overall_status": overall,
        "stage_permissions": {
            "stage1_data_foundation": phase1_ready,
            "stage2_market_overview": bool(stage3_ready),
            "stage3_sector_rotation": bool(stage3_ready),
            "stage4_stock_discovery": bool(stage4_ready),
            "stage5_fundamental_analysis": bool(stage5_ready),
            "stage3_index_rotation": bool(stage3_ready),
            "stage3_participation": bool(stage3_ready),
            "stage4_stock_discovery": bool(stage4_ready),
            "stage5_fundamentals": bool(stage5_ready),
            "research_alerts": bool(alerts_ready),
        },
        "coverage": {
            "legacy_nse_price_rows": legacy_price_rows,
            "legacy_nse_sessions": legacy_price_sessions,
            "legacy_nse_start": legacy_price_start,
            "legacy_nse_end": legacy_price_end,
            "index_benchmark_sessions": index_sessions,
            "normalized_price_rows": price_rows,
            "normalized_price_start": price_min,
            "normalized_price_end": price_max,
            "verified_listings": counts,
            "main_board_master_exchanges": sorted(main_board_master_exchanges),
            "main_board_price_exchanges": sorted(main_board_price_exchanges),
        },
        "checks": checks,
        "limitations": [c["detail"] for c in checks if c["status"] in {"FAIL", "WARNING"}],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--report", default="reports/operational_readiness.json")
    parser.add_argument("--github-output", help="write stage permission outputs for GitHub Actions")
    args = parser.parse_args()
    root = Path(args.root)
    report = evaluate_readiness(root)
    target = root / args.report
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    if args.github_output:
        permissions = report["stage_permissions"]
        with open(args.github_output, "a", encoding="utf-8") as handle:
            handle.write(f"stage4_ready={str(permissions['stage4_stock_discovery']).lower()}\n")
            handle.write(f"stage5_ready={str(permissions['stage5_fundamentals']).lower()}\n")
            handle.write(f"alerts_ready={str(permissions['research_alerts']).lower()}\n")
    print(json.dumps(report, indent=2, default=str))
    return 0 if report["stage_permissions"]["stage3_index_rotation"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
