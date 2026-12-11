import pandas as pd
import pytest

from scripts.fundamentals import calculate_fundamentals, score_record
from scripts.market_environment import calculate_environment
from scripts.research_alerts import build_alerts
from scripts.sector_rotation_v2 import calculate_scorecard
from scripts.stock_discovery import (_clean_prices, calculate_daily_rs, calculate_period_rs,
                                     calculate_technical_setups, resample_completed_prices)
from scripts.phase4_discovery_views import build_sector_led_view, build_zero_crossover_view


def market_fixture(days=270):
    dates = pd.bdate_range("2025-01-01", periods=days)
    index = pd.DataFrame([{"DATE": d, "INDEX": "Nifty 500", "CLOSE": 100 + i,
                           "CATEGORY": "Broad"} for i, d in enumerate(dates)])
    prices = pd.DataFrame([{"TRADE_DATE": d, "SECURITY_ID": "S1", "LISTING_ID": "L1", "ISIN": "IN0001",
                            "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD", "EXCHANGE_SECURITY_CODE": "1",
                            "SYMBOL": "AAA", "SERIES": "EQ", "OPEN": 100 + 2*i, "HIGH": 101 + 2*i,
                            "LOW": 99 + 2*i, "CLOSE": 100 + 2*i, "VOLUME": 1000+i,
                            "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED", "PRICE_SOURCE": "fixture",
                            "VERIFICATION_STATUS": "VERIFIED"} for i, d in enumerate(dates)])
    calendar = pd.DataFrame([{"EXCHANGE": "NSE", "SESSION_DATE": d, "SESSION_STATUS": "OPEN",
                              "SOURCE": "fixture", "VERIFICATION_STATUS": "VERIFIED"} for d in dates])
    return dates, index, prices, calendar


def test_stock_rs_requires_h_plus_one_sessions_and_exact_prices():
    dates, index, prices, _ = market_fixture(125)
    result = calculate_daily_rs(prices, index)
    latest = result[result["AS_OF_DATE"].eq(dates[-1].date().isoformat())].iloc[0]
    assert latest["RS_STATUS_123S"] == "AVAILABLE"
    assert latest["RS_123S_PP"] == pytest.approx(latest["STOCK_RETURN_123S_PCT"] - latest["NIFTY500_RETURN_123S_PCT"])
    missing = prices[prices["TRADE_DATE"].ne(dates[-1])]
    result = calculate_daily_rs(missing, index)
    latest = result[result["AS_OF_DATE"].eq(dates[-1].date().isoformat())].iloc[0]
    assert latest["RS_STATUS_5S"] == "MISSING EXACT-DATE PRICE"


def test_stock_rs_flags_mixed_adjustment_basis_instead_of_mixing():
    dates, index, prices, _ = market_fixture(130)
    prices.loc[prices["TRADE_DATE"].eq(dates[-20]), "PRICE_ADJUSTMENT_STATUS"] = "ADJUSTED"
    result = calculate_daily_rs(prices, index)
    latest = result[result["AS_OF_DATE"].eq(dates[-1].date().isoformat())].iloc[0]
    assert latest["RS_STATUS_123S"] == "MIXED ADJUSTMENT BASIS"


def test_period_rs_uses_calendar_completed_periods_and_counts_positive_streak():
    dates, index, prices, calendar = market_fixture(270)
    result = calculate_period_rs(prices, index, calendar, "WEEKLY")
    available = result[result["RS_STATUS"].eq("AVAILABLE")]
    assert not available.empty
    assert available["CONSECUTIVE_PERIODS_ABOVE_ZERO"].max() > 0
    assert set(result["CROSSOVER_DIRECTION"]).issubset({"NO CROSSOVER", "CROSSED ABOVE ZERO", "CROSSED BELOW ZERO", "NOT AVAILABLE"})
    current_period_start = dates[-1].to_period("W-SUN").start_time.date().isoformat()
    assert not result["PERIOD_START"].eq(current_period_start).any()


def test_period_scans_without_calendar_are_explicitly_unavailable():
    _, index, prices, _ = market_fixture(150)
    result = calculate_period_rs(prices, index, None, "MONTHLY")
    assert not result.empty
    assert result["RS_STATUS"].str.contains("PENDING CALENDAR VERIFICATION").all()
    assert result["CROSSOVER_DIRECTION"].eq("NOT AVAILABLE").all()


def test_technical_candidates_report_history_and_ema_fields():
    _, _, prices, _ = market_fixture(250)
    result = calculate_technical_setups(prices)
    row = result.iloc[0]
    assert row["EMA_9"] > 0 and row["EMA_20"] > 0 and row["EMA_50"] > 0 and row["EMA_200"] > 0
    assert row["EMA_BULLISH_ALIGNMENT_STATUS"] == "YES"
    assert row["SCORE_COVERAGE_PCT"] < 100
    assert row["SCORE_STATUS"] == "PROVISIONAL"


def test_market_environment_uses_five_state_vocabulary_and_history_gates():
    dates, index, _, _ = market_fixture(250)
    index = pd.concat([index, pd.DataFrame([{"DATE": d, "INDEX": name, "CLOSE": 90 + i*1.2}
                       for i, d in enumerate(dates) for name in ("Nifty 50", "Nifty Midcap 150", "Nifty Smallcap 250")])], ignore_index=True)
    result = calculate_environment(index)
    assert result.iloc[-1]["MARKET_ENVIRONMENT"] in {"STRONG", "SUPPORTIVE", "NEUTRAL", "WEAK", "VERY WEAK", "NOT AVAILABLE"}
    assert result.iloc[20]["MARKET_ENVIRONMENT"] == "NOT AVAILABLE"


def test_scorecard_keeps_partial_scores_unranked():
    history = pd.DataFrame([{"AS_OF_DATE": "2026-01-01", "INDEX": "Nifty IT", "CATEGORY": "Sector",
                             "RS_1M_PP": 2, "RS_3M_PP": 1, "RS_6M_PP": 2, "RS_12M_PP": 3,
                             "RS_1M_CHANGE_1M_PP": 1, "RETURN_1M_PCT": 3, "RETURN_3M_PCT": 6}])
    out = calculate_scorecard(history, pd.DataFrame(), pd.DataFrame())
    assert out.iloc[0]["SCORE_STATUS"] == "PROVISIONAL"
    assert pd.isna(out.iloc[0]["CATEGORY_RANK_V2"])


def test_fundamentals_use_only_published_verified_observations_as_of_date():
    data = pd.DataFrame([
        {"SECURITY_ID": "S1", "PERIOD_END": "2025-12-31", "PERIOD_TYPE": "Q", "PUBLICATION_DATE": "2026-02-15",
         "SOURCE": "filing", "CURRENCY_UNIT": "INR_CRORE", "CONSOLIDATION_BASIS": "CONSOLIDATED", "VERIFICATION_STATUS": "VERIFIED", "REVENUE_GROWTH_PCT": 12,
         "NET_PROFIT_GROWTH_PCT": 15, "OPERATING_MARGIN_PCT": 12, "NET_PROFIT": 10,
         "CFO": 12, "FCF": 3, "DEBT_TO_EQUITY": .4, "ROE_PCT": 16, "ROCE_PCT": 18,
         "CAPEX_GROWTH_PCT": 15, "ORDER_BOOK_GROWTH_PCT": 11},
        {"SECURITY_ID": "S1", "PERIOD_END": "2026-03-31", "PERIOD_TYPE": "Q", "PUBLICATION_DATE": "2026-05-20",
         "SOURCE": "filing", "CURRENCY_UNIT": "INR_CRORE", "CONSOLIDATION_BASIS": "CONSOLIDATED", "VERIFICATION_STATUS": "PENDING_VERIFICATION", "REVENUE_GROWTH_PCT": 99},
    ])
    result = calculate_fundamentals(data, ["2026-01-31", "2026-03-01", "2026-06-01"])
    assert result["AS_OF_DATE"].tolist() == ["2026-03-01", "2026-06-01"]
    assert result.iloc[0]["SCORE_STATUS"] == "ACTIVE"
    assert result.iloc[1]["SCORE_STATUS"] == "PENDING VERIFICATION"
    missing = calculate_fundamentals(data.iloc[[1]], ["2026-06-01"])
    assert missing.iloc[0]["SCORE_STATUS"] == "PENDING VERIFICATION"


def test_unavailable_fundamental_components_are_not_scored_zero():
    components, score, coverage = score_record({"REVENUE_GROWTH_PCT": 0})
    assert components["GROWTH"] == 50
    assert pd.isna(components["PROFITABILITY"])
    assert coverage == 20
    assert score == 50


def test_alerts_include_only_fresh_crossovers_and_verified_company_events():
    weekly = pd.DataFrame([{"AS_OF_DATE": "2026-01-02", "SECURITY_ID": "S1", "LISTING_ID": "L1",
                            "SYMBOL": "AAA", "EXCHANGE": "NSE", "LISTING_SEGMENT": "SME",
                            "CROSSOVER_DIRECTION": "CROSSED ABOVE ZERO", "RS_CLOSE_PP": 1.2,
                            "CONSECUTIVE_PERIODS_ABOVE_ZERO": 1}])
    events = pd.DataFrame([
        {"SECURITY_ID": "S1", "EVENT_TYPE": "ORDER", "ANNOUNCEMENT_DATE": "2026-01-01",
         "SOURCE": "filing", "CURRENCY_UNIT": "INR_CRORE", "CONSOLIDATION_BASIS": "CONSOLIDATED", "VERIFICATION_STATUS": "VERIFIED", "DETAILS": "new verified order"},
        {"SECURITY_ID": "S2", "EVENT_TYPE": "CAPEX", "ANNOUNCEMENT_DATE": "2026-01-01",
         "SOURCE": "unverified", "VERIFICATION_STATUS": "PENDING_VERIFICATION", "DETAILS": "unverified"},
    ])
    alerts = build_alerts(weekly=weekly, events=events)
    assert set(alerts["ALERT_TYPE"]) == {"VERIFIED_COMPANY_EVENT"}
    assert alerts["SECURITY_ID"].eq("S2").sum() == 0



def test_stock_discovery_excludes_sme_listings_from_v1_universe():
    _, _, prices, _ = market_fixture(130)
    sme = prices.copy()
    sme["SECURITY_ID"] = "S-SME"
    sme["LISTING_ID"] = "L-SME"
    sme["LISTING_SEGMENT"] = "SME"
    cleaned = _clean_prices(pd.concat([prices, sme], ignore_index=True))
    assert set(cleaned["LISTING_SEGMENT"]) == {"MAIN_BOARD"}
    assert set(cleaned["LISTING_ID"]) == {"L1"}


def test_weekly_and_monthly_price_resampling_excludes_incomplete_periods():
    dates, _, prices, _ = market_fixture(270)
    weekly = resample_completed_prices(prices, "WEEKLY")
    monthly = resample_completed_prices(prices, "MONTHLY")
    assert not weekly.empty and not monthly.empty
    latest_week = dates[-1].to_period("W-FRI")
    latest_month = dates[-1].to_period("M")
    assert pd.Timestamp(weekly["TRADE_DATE"].max()).to_period("W-FRI") < latest_week
    assert pd.Timestamp(monthly["TRADE_DATE"].max()).to_period("M") < latest_month
    assert weekly.iloc[-1]["LISTING_SEGMENT"] == "MAIN_BOARD"
    last_month = pd.Timestamp(monthly["TRADE_DATE"].max()).to_period("M")
    last_month_daily = prices[pd.to_datetime(prices["TRADE_DATE"]).dt.to_period("M").eq(last_month)]
    assert monthly.iloc[-1]["CLOSE"] == last_month_daily.sort_values("TRADE_DATE").iloc[-1]["CLOSE"]
    assert weekly.iloc[-1]["HIGH"] >= weekly.iloc[-1]["CLOSE"]
    assert weekly.iloc[-1]["LOW"] <= weekly.iloc[-1]["CLOSE"]

def test_phase4_sector_led_view_shows_all_stocks_and_rs_acceleration():
    dates = pd.bdate_range("2026-01-01", periods=75)
    rows = []
    for i, day in enumerate(dates):
        rows.append({"AS_OF_DATE": day, "SECURITY_ID": "S1", "LISTING_ID": "L1",
                     "SYMBOL": "AAA", "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD",
                     "SECTOR_ID": "IT", "RS_5S_PP": float(i), "RS_10S_PP": float(i+1),
                     "RS_15S_PP": float(i+2), "RS_21S_PP": float(i+3),
                     "RS_63S_PP": float(i+4)})
    daily = pd.DataFrame(rows)
    sector = pd.DataFrame([{"AS_OF_DATE": dates[-1], "INDEX": "Nifty IT", "CATEGORY": "Sector",
                            "RS_1M_PP": 2.5, "RS_3M_PP": 4.0}])
    mapping = pd.DataFrame([{"GROUP_TYPE": "SECTOR", "GROUP_ID": "IT", "BENCHMARK_INDEX": "Nifty IT",
                             "EFFECTIVE_FROM": "2025-01-01", "EFFECTIVE_TO": pd.NA,
                             "SOURCE": "verified mapping", "VERIFICATION_STATUS": "VERIFIED"}])
    result = build_sector_led_view(daily, sector, mapping)
    assert len(result) == 1
    assert result.iloc[0]["SYMBOL"] == "AAA"
    assert result.iloc[0]["RS_ACCEL_1W_PP"] == pytest.approx(5.0)
    assert result.iloc[0]["RS_ACCEL_3M_PP"] == pytest.approx(63.0)
    assert result.iloc[0]["STOCK_RANK_IN_SECTOR"] == 1


def test_phase4_weekly_monthly_crossovers_are_independent_and_full_universe():
    daily = pd.DataFrame([{"LISTING_ID": "L1", "AS_OF_DATE": "2026-12-01", "SECTOR_ID": "IT"}])
    weekly = pd.DataFrame([{"AS_OF_DATE": "2026-11-27", "PERIOD_START": "2026-11-23",
                            "PERIOD_END": "2026-11-29", "SECURITY_ID": "S1", "LISTING_ID": "L1",
                            "SYMBOL": "AAA", "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD",
                            "PREVIOUS_PERIOD_RS_PP": -1.0, "RS_CLOSE_PP": 1.2,
                            "RS_SIDE": "ABOVE ZERO", "CROSSOVER_DIRECTION": "CROSSED ABOVE ZERO",
                            "PERIOD_STATUS": "COMPLETE"}])
    monthly = weekly.copy()
    monthly["AS_OF_DATE"] = "2026-10-30"
    monthly["PERIOD_START"] = "2026-10-01"
    monthly["PERIOD_END"] = "2026-10-31"
    master = pd.DataFrame([{"SECURITY_ID": "S1", "LISTING_ID": "L1",
                            "COMPANY_NAME": "Synthetic Alpha Ltd",
                            "EFFECTIVE_FROM": "2020-01-01", "EFFECTIVE_TO": pd.NaT,
                            "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "synthetic"}])
    result = build_zero_crossover_view(weekly, monthly, daily, master)
    assert set(result["FREQUENCY"]) == {"WEEKLY", "MONTHLY"}
    assert result["CURRENT_ABOVE_ZERO"].eq("YES").all()
    assert result["SECTOR_ID"].eq("IT").all()
    assert result["COMPANY_NAME"].eq("Synthetic Alpha Ltd").all()


def test_zero_net_profit_does_not_receive_positive_profit_score():
    components, _, _ = score_record({"NET_PROFIT": 0, "OPERATING_MARGIN_PCT": 5})
    assert components["PROFITABILITY"] == pytest.approx(25.0)

def test_verified_holiday_can_close_a_period_without_fabricating_a_price():
    dates, index, prices, calendar = market_fixture(270)
    fridays = [d for d in dates if d.weekday() == 4]
    holiday = fridays[5]
    index = index[index["DATE"].ne(holiday)].copy()
    prices = prices[prices["TRADE_DATE"].ne(holiday)].copy()
    calendar.loc[calendar["SESSION_DATE"].eq(holiday), "SESSION_STATUS"] = "HOLIDAY"
    result = calculate_period_rs(prices, index, calendar, "WEEKLY")
    period_start = holiday.to_period("W-SUN").start_time.date().isoformat()
    row = result[result["PERIOD_START"].eq(period_start)].iloc[0]
    assert row["PERIOD_STATUS"] == "COMPLETE"
    assert row["AS_OF_DATE"] < holiday.date().isoformat()


def test_unknown_weekday_blocks_weekly_period_completion_and_crossover():
    dates, index, prices, calendar = market_fixture(270)
    fridays = [d for d in dates if d.weekday() == 4]
    missing_date = fridays[5]
    index = index[index["DATE"].ne(missing_date)].copy()
    prices = prices[prices["TRADE_DATE"].ne(missing_date)].copy()
    calendar.loc[calendar["SESSION_DATE"].eq(missing_date), "SESSION_STATUS"] = "UNKNOWN"
    calendar.loc[calendar["SESSION_DATE"].eq(missing_date), "VERIFICATION_STATUS"] = "PENDING_VERIFICATION"
    result = calculate_period_rs(prices, index, calendar, "WEEKLY")
    period_start = missing_date.to_period("W-SUN").start_time.date().isoformat()
    row = result[result["PERIOD_START"].eq(period_start)].iloc[0]
    assert row["PERIOD_STATUS"] == "INCOMPLETE"
    assert row["RS_STATUS"] == "INCOMPLETE PERIOD OR CALENDAR VERIFICATION"
    assert pd.isna(row["RS_CLOSE_PP"])
