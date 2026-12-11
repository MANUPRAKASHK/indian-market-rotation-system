"""End-to-end contract fixture using synthetic data only; never production inputs."""
from pathlib import Path

import pandas as pd

from scripts.fundamentals import calculate_fundamentals
from scripts.market_environment import calculate_environment
from scripts.sector_participation import calculate_participation
from scripts.sector_rotation_history import calculate_history
from scripts.sector_rotation_v2 import calculate_scorecard
from scripts.stock_discovery import calculate_daily_rs, calculate_period_rs, apply_verified_classification
from scripts.phase4_discovery_views import build_sector_led_view, build_zero_crossover_view


def test_synthetic_five_stage_sample_is_exchange_separated_and_dashboard_compatible(tmp_path):
    dates = pd.bdate_range("2025-01-01", periods=270)
    future_calendar_date = dates[-1] + pd.offsets.BDay(1)
    listings = [
        # Synthetic dual listing: independent listing IDs and different listing start dates.
        ("SEC-A", "NSE-A", "NSE", "MAIN_BOARD", "A", 1.0),
        ("SEC-A", "BSE-A", "BSE", "MAIN_BOARD", "500001", 0.9),
        ("SEC-B", "NSE-B", "NSE", "SME", "B", 1.2),
        ("SEC-C", "BSE-C", "BSE", "SME", "500003", 1.1),
    ]
    prices = []
    for security, listing, exchange, segment, code, slope in listings:
        start = 10 if listing == "BSE-A" else 0
        for i, day in enumerate(dates[start:], start=start):
            close = 100 + slope * i + (0.0009 * i * i)
            prices.append({"TRADE_DATE": day, "SECURITY_ID": security, "LISTING_ID": listing,
                           "ISIN": "SYNTHETIC-ISIN-A" if security == "SEC-A" else f"SYNTHETIC-{security}",
                           "EXCHANGE": exchange, "LISTING_SEGMENT": segment,
                           "EXCHANGE_SECURITY_CODE": code, "SYMBOL": security[-1], "SERIES": "EQ",
                           "OPEN": close * .995, "HIGH": close * 1.01, "LOW": close * .99,
                           "CLOSE": close, "VOLUME": 1000 + i,
                           "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED", "PRICE_SOURCE": "SYNTHETIC TEST FIXTURE",
                           "VERIFICATION_STATUS": "VERIFIED"})
    prices = pd.DataFrame(prices)

    index_rows = []
    for i, day in enumerate(dates):
        benchmark = 1000 + i * 1.25 + .001 * i * i
        index_rows.extend([
            {"DATE": day, "INDEX": "Nifty 500", "CATEGORY": "Broad", "CLOSE": benchmark},
            {"DATE": day, "INDEX": "Nifty IT", "CATEGORY": "Sector", "CLOSE": benchmark * (1 + .0003 * i)},
        ])
    indices = pd.DataFrame(index_rows)
    calendar = pd.DataFrame([
        {"EXCHANGE": exchange, "SESSION_DATE": day, "SESSION_STATUS": "OPEN",
         "SOURCE": "SYNTHETIC TEST FIXTURE", "VERIFICATION_STATUS": "VERIFIED"}
        for exchange in ("NSE", "BSE") for day in list(dates) + [future_calendar_date]
    ])

    daily = calculate_daily_rs(prices, indices)
    latest = daily[(daily["LISTING_ID"].eq("NSE-A")) & daily["AS_OF_DATE"].eq(dates[-1].date().isoformat())].iloc[0]
    assert latest["RS_STATUS_123S"] == "AVAILABLE"
    assert latest["RS_123S_PP"] == latest["STOCK_RETURN_123S_PCT"] - latest["NIFTY500_RETURN_123S_PCT"]
    assert set(daily["EXCHANGE"]) == {"NSE", "BSE"}
    # V1 universe explicitly excludes SME listings from stock discovery.
    assert set(daily["LISTING_SEGMENT"]) == {"MAIN_BOARD"}

    weekly = calculate_period_rs(prices, indices, calendar, "WEEKLY")
    monthly = calculate_period_rs(prices, indices, calendar, "MONTHLY")
    classifications = pd.DataFrame([
        {"SECURITY_ID": "SEC-A", "SECTOR_ID": "IT", "INDUSTRY_ID": "SOFTWARE",
         "THEME_IDS": "", "MARKET_CAP_GROUP": "MID", "EFFECTIVE_FROM": dates[0],
         "EFFECTIVE_TO": pd.NaT, "VERIFICATION_STATUS": "VERIFIED",
         "SOURCE": "SYNTHETIC TEST FIXTURE"},
        {"SECURITY_ID": "SEC-B", "SECTOR_ID": "IT", "INDUSTRY_ID": "SOFTWARE",
         "THEME_IDS": "", "MARKET_CAP_GROUP": "SMALL", "EFFECTIVE_FROM": dates[0],
         "EFFECTIVE_TO": pd.NaT, "VERIFICATION_STATUS": "VERIFIED",
         "SOURCE": "SYNTHETIC TEST FIXTURE"},
    ])
    daily = apply_verified_classification(daily, classifications)
    weekly = apply_verified_classification(weekly, classifications)
    monthly = apply_verified_classification(monthly, classifications)
    assert not weekly.empty and not monthly.empty
    assert weekly["FREQUENCY"].eq("WEEKLY").all()
    assert monthly["FREQUENCY"].eq("MONTHLY").all()
    assert not weekly["PERIOD_START"].eq(dates[-1].to_period("W-SUN").start_time.date().isoformat()).any()
    assert not monthly["PERIOD_START"].eq(dates[-1].to_period("M").start_time.date().isoformat()).any()

    rotation = calculate_history(indices)
    rotation_day = rotation[rotation["AS_OF_DATE"].eq(dates[-1].date().isoformat())]
    assert not rotation_day.empty
    assert "RS_1M_PP" in rotation.columns and "ROTATION_PHASE" in rotation.columns
    environment = calculate_environment(indices)
    assert environment["MARKET_ENVIRONMENT"].notna().any()

    member_rows = []
    for security, listing, exchange, segment, _, _ in listings:
        if listing == "BSE-A":
            continue  # A dual-listed security contributes once to this synthetic index.
        member_rows.append({"INDEX": "Nifty IT", "CATEGORY": "Sector", "SECURITY_ID": security,
                            "LISTING_ID": listing, "EXCHANGE": exchange, "LISTING_SEGMENT": segment,
                            "EFFECTIVE_FROM": dates[0], "EFFECTIVE_TO": pd.NaT,
                            "WEIGHT_PCT": 100 / 3, "SOURCE": "SYNTHETIC TEST FIXTURE",
                            "VERIFICATION_STATUS": "VERIFIED"})
    membership = pd.DataFrame(member_rows)
    breadth = calculate_participation(prices.rename(columns={"TRADE_DATE": "DATE"}), membership,
                                      calendar[calendar["SESSION_DATE"].le(dates[-1])], [dates[-1]])
    assert not breadth.empty
    assert breadth["ELIGIBLE_20DMA_COUNT"].gt(0).any()
    scorecard = calculate_scorecard(rotation, breadth, None)
    assert {"V2_SCORE", "SCORE_COVERAGE_PCT", "SCORE_STATUS"}.issubset(scorecard.columns)
    benchmark_mapping = pd.DataFrame([{
        "GROUP_TYPE": "SECTOR", "GROUP_ID": "IT", "BENCHMARK_INDEX": "Nifty IT",
        "EFFECTIVE_FROM": dates[0], "EFFECTIVE_TO": pd.NaT,
        "SOURCE": "SYNTHETIC TEST FIXTURE", "VERIFICATION_STATUS": "VERIFIED",
    }])
    security_master = pd.DataFrame([
        {"SECURITY_ID": "SEC-A", "LISTING_ID": listing, "COMPANY_NAME": "Synthetic Alpha Ltd",
         "EFFECTIVE_FROM": dates[0], "EFFECTIVE_TO": pd.NaT,
         "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "SYNTHETIC TEST FIXTURE"}
        for listing in ("NSE-A", "BSE-A")
    ])
    sector_led = build_sector_led_view(daily, rotation, benchmark_mapping, security_master)
    crossovers = build_zero_crossover_view(weekly, monthly, daily, security_master)
    assert set(sector_led["SECURITY_ID"]) == {"SEC-A"}
    assert set(sector_led["EXCHANGE"]) == {"NSE / BSE"}
    assert set(sector_led["COMPANY_NAME"]) == {"Synthetic Alpha Ltd"}
    assert not crossovers.duplicated(["FREQUENCY", "SECURITY_ID"]).any()

    fundamentals = pd.DataFrame([{
        "SECURITY_ID": "SEC-A", "PERIOD_END": "2025-12-31", "PERIOD_TYPE": "Q",
        "PUBLICATION_DATE": "2026-02-15", "SOURCE": "SYNTHETIC TEST FIXTURE",
        "CURRENCY_UNIT": "INR_CRORE", "CONSOLIDATION_BASIS": "CONSOLIDATED",
        "VERIFICATION_STATUS": "VERIFIED", "REVENUE_GROWTH_PCT": 12,
        "NET_PROFIT_GROWTH_PCT": 15, "OPERATING_MARGIN_PCT": 12, "NET_PROFIT": 10,
        "CFO": 12, "FCF": 3, "DEBT_TO_EQUITY": .4, "ROE_PCT": 16, "ROCE_PCT": 18,
        "CAPEX_GROWTH_PCT": 15, "ORDER_BOOK_GROWTH_PCT": 11,
    }])
    quality = calculate_fundamentals(fundamentals, ["2026-02-28"])
    assert quality.iloc[0]["SCORE_STATUS"] == "ACTIVE"

    # Round-trip only into pytest's temporary directory; never into data/.
    outputs = {
        "stock_rs_daily_history.csv": daily,
        "stock_rs_weekly_history.csv": weekly,
        "stock_rs_monthly_history.csv": monthly,
        "sector_index_rotation_history.csv": rotation,
        "sector_participation_history.csv": breadth,
        "sector_rotation_scorecard_v2.csv": scorecard,
        "market_environment_history.csv": environment,
        "fundamental_quality_history.csv": quality,
        "phase4_sector_led_stocks.csv": sector_led,
        "phase4_rs_zero_crossovers.csv": crossovers,
    }
    for filename, frame in outputs.items():
        path = tmp_path / filename
        frame.to_csv(path, index=False)
        assert len(pd.read_csv(path)) == len(frame)

    root = Path(__file__).resolve().parents[1]
    dashboard_contracts = {
        "stock-discovery.html": ["phase4_sector_led_stocks.csv", "phase4_rs_zero_crossovers.csv"],
        "sector-rotation-stage3.html": ["sector_index_rotation_history.csv", "sector_participation_history.csv", "sector_rotation_scorecard_v2.csv"],
        "market-overview.html": ["sector_index_rotation_history.csv", "market_environment_history.csv"],
        "fundamentals.html": ["fundamental_quality_history.csv"],
    }
    for page, filenames in dashboard_contracts.items():
        source = (root / "dashboard" / page).read_text(encoding="utf-8")
        for filename in filenames:
            assert filename in source
