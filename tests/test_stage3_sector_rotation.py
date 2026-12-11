import pandas as pd
import pytest

from scripts.sector_rotation_history import HORIZONS, calculate_history
from scripts.sector_participation import (
    add_missing_group_rows,
    calculate_participation,
    unavailable_history,
)


def make_index_history(days=70):
    dates = pd.bdate_range("2026-01-01", periods=days)
    rows = []
    benchmark = [100.0 * (1.01 ** i) for i in range(days)]
    relative_it, relative_pharma = [1.0], [1.0]
    for i in range(1, days):
        relative_it.append(relative_it[-1] * (0.985 if i < 50 else 1.02))
        relative_pharma.append(relative_pharma[-1] * (0.995 if i < 50 else 0.98))
    for i, date in enumerate(dates):
        rows.extend([
            {"DATE": date, "INDEX": "Nifty 500", "CATEGORY": "Broad", "CLOSE": benchmark[i]},
            {"DATE": date, "INDEX": "Nifty IT", "CATEGORY": "Sector", "CLOSE": benchmark[i] * relative_it[i]},
            {"DATE": date, "INDEX": "Nifty Pharma", "CATEGORY": "Sector", "CLOSE": benchmark[i] * relative_pharma[i]},
        ])
    return pd.DataFrame(rows)


def test_all_return_and_rs_horizons_use_exact_h_session_base():
    master = make_index_history(253)
    out = calculate_history(master)
    latest_date = master["DATE"].max()
    latest = out[out["AS_OF_DATE"].eq(latest_date.date().isoformat())].set_index("INDEX")
    sessions = sorted(master["DATE"].unique())
    for label, horizon in HORIZONS.items():
        base_date = sessions[-1 - horizon]
        stock_base = master[(master["DATE"].eq(base_date)) & master["INDEX"].eq("Nifty IT")]["CLOSE"].iloc[0]
        bench_base = master[(master["DATE"].eq(base_date)) & master["INDEX"].eq("Nifty 500")]["CLOSE"].iloc[0]
        bench_latest = master[(master["DATE"].eq(latest_date)) & master["INDEX"].eq("Nifty 500")]["CLOSE"].iloc[0]
        expected_stock = (latest.loc["Nifty IT", "CLOSE"] / stock_base - 1) * 100
        expected_bench = (bench_latest / bench_base - 1) * 100
        assert latest.loc["Nifty IT", f"RETURN_{label}_PCT"] == pytest.approx(expected_stock)
        assert latest.loc["Nifty IT", f"NIFTY500_RETURN_{label}_PCT"] == pytest.approx(expected_bench)
        assert latest.loc["Nifty IT", f"RS_{label}_PP"] == pytest.approx(expected_stock - expected_bench)
        assert latest.loc["Nifty IT", f"RS_STATUS_{label}"] == "AVAILABLE"


def test_insufficient_horizons_and_improvement_warmup_are_unavailable():
    out = calculate_history(make_index_history(70))
    short = out[out["HISTORY_SESSIONS"].eq(22)]
    assert short["RS_STATUS_1M"].eq("AVAILABLE").all()
    assert short["RS_STATUS_3M"].eq("NOT AVAILABLE").all()
    latest = out[out["HISTORY_SESSIONS"].eq(70)]
    assert latest["RS_STATUS_3M"].eq("AVAILABLE").all()
    assert latest["RS_STATUS_6M"].eq("NOT AVAILABLE").all()
    assert latest["RS_STATUS_12M"].eq("NOT AVAILABLE").all()
    assert latest["RS_TREND_STATUS"].eq("AVAILABLE").all()
    latest_by_index = latest.set_index("INDEX")
    assert latest_by_index.loc["Nifty IT", "ROTATION_PHASE"] == "IMPROVING"
    assert latest_by_index.loc["Nifty Pharma", "ROTATION_PHASE"] == "LAGGING"


def test_missing_benchmark_observation_preserves_session_slot_and_status():
    master = make_index_history(35)
    dates = sorted(master["DATE"].unique())
    missing_date = dates[15]
    master = master[~(master["DATE"].eq(missing_date) & master["INDEX"].eq("Nifty 500"))]
    out = calculate_history(master)
    missing_row = out[out["AS_OF_DATE"].eq(missing_date.date().isoformat()) &
                      out["INDEX"].eq("Nifty IT")].iloc[0]
    assert missing_row["BENCHMARK_STATUS"] == "NOT AVAILABLE"
    assert missing_row["RS_STATUS_1M"] == "NOT AVAILABLE"
    latest = out[out["AS_OF_DATE"].eq(dates[-1].date().isoformat()) &
                 out["INDEX"].eq("Nifty IT")].iloc[0]
    base_date = dates[-1 - HORIZONS["1M"]]
    stock_base = master[(master["DATE"].eq(base_date)) & master["INDEX"].eq("Nifty IT")]["CLOSE"].iloc[0]
    bench_base = master[(master["DATE"].eq(base_date)) & master["INDEX"].eq("Nifty 500")]["CLOSE"].iloc[0]
    bench_latest = master[(master["DATE"].eq(dates[-1])) & master["INDEX"].eq("Nifty 500")]["CLOSE"].iloc[0]
    expected = (latest["CLOSE"] / stock_base - 1) * 100 - (bench_latest / bench_base - 1) * 100
    assert latest["RS_1M_PP"] == pytest.approx(expected)
    assert latest["HISTORY_SESSIONS"] == len(dates)


def test_zero_rs_is_neutral_and_benchmark_is_not_ranked_or_classified():
    master = make_index_history(70)
    benchmark = master[master["INDEX"].eq("Nifty 500")].copy()
    benchmark["INDEX"] = "Nifty Flat"
    benchmark["CATEGORY"] = "Sector"
    master = pd.concat([master, benchmark], ignore_index=True)
    out = calculate_history(master)
    latest = out[out["HISTORY_SESSIONS"].eq(70)].set_index("INDEX")
    assert latest.loc["Nifty Flat", "RS_1M_PP"] == pytest.approx(0)
    assert latest.loc["Nifty Flat", "RS_3M_PP"] == pytest.approx(0)
    assert latest.loc["Nifty Flat", "ROTATION_PHASE"] == "NEUTRAL"
    assert latest.loc["Nifty Flat", "RS_DIRECTION"] == "UNCHANGED"
    assert latest.loc["Nifty 500", "ROTATION_PHASE"] == "NOT APPLICABLE"
    assert pd.isna(latest.loc["Nifty 500", "CATEGORY_RANK_1M"])


def test_negative_rs_classification_and_tied_ranks():
    master = make_index_history(70)
    copy = master[master["INDEX"].eq("Nifty Pharma")].copy()
    copy["INDEX"] = "Nifty Pharma Copy"
    master = pd.concat([master, copy], ignore_index=True)
    out = calculate_history(master)
    latest = out[out["HISTORY_SESSIONS"].eq(70)].set_index("INDEX")
    assert latest.loc["Nifty Pharma", "ROTATION_PHASE"] == "LAGGING"
    assert latest.loc["Nifty Pharma", "RS_DIRECTION"] == "DETERIORATING"
    assert latest.loc["Nifty Pharma", "CATEGORY_RANK_1M"] == latest.loc["Nifty Pharma Copy", "CATEGORY_RANK_1M"]


def test_conflicting_duplicate_index_closes_are_rejected():
    master = make_index_history(25)
    duplicate = master.iloc[[0]].copy()
    duplicate["CLOSE"] = 999
    with pytest.raises(ValueError, match="Conflicting duplicate"):
        calculate_history(pd.concat([master, duplicate], ignore_index=True))


def make_participation_inputs(days=220):
    dates = pd.bdate_range("2025-01-01", periods=days)
    price_rows = []
    for listing_id, security_id, segment, slope in [
        ("L1", "S1", "MAIN_BOARD", 1.0), ("L2", "S2", "SME", 2.0)
    ]:
        for i, date in enumerate(dates):
            price_rows.append({"DATE": date, "SECURITY_ID": security_id, "LISTING_ID": listing_id,
                               "EXCHANGE": "NSE", "LISTING_SEGMENT": segment,
                               "CLOSE": 100 + slope * i, "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED",
                               "VERIFICATION_STATUS": "VERIFIED"})
    member_rows = [
        {"INDEX": "Nifty IT", "CATEGORY": "Sector", "SECURITY_ID": security_id,
         "LISTING_ID": listing_id, "EXCHANGE": "NSE", "LISTING_SEGMENT": segment,
         "EFFECTIVE_FROM": dates[0], "EFFECTIVE_TO": pd.NaT,
         "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "official fixture", "WEIGHT_PCT": weight}
        for listing_id, security_id, segment, weight in [
            ("L1", "S1", "MAIN_BOARD", 60), ("L2", "S2", "SME", 40)
        ]
    ]
    calendar = pd.DataFrame([{"EXCHANGE": "NSE", "SESSION_DATE": date,
                              "SESSION_STATUS": "OPEN", "SOURCE": "official fixture",
                              "VERIFICATION_STATUS": "VERIFIED"}
                             for date in dates])
    return dates, pd.DataFrame(price_rows), pd.DataFrame(member_rows), calendar


def test_dma_and_top_five_use_only_verified_main_board_listings():
    dates, prices, members, calendar = make_participation_inputs()
    result = calculate_participation(prices, members, calendar, [dates[-1]])
    assert set(result["LISTING_SEGMENT"]) == {"MAIN_BOARD"}
    assert result["VERIFIED_CONSTITUENT_COUNT"].eq(1).all()
    assert result["ABOVE_20DMA_PCT"].eq(100).all()
    assert result["ABOVE_50DMA_PCT"].eq(100).all()
    assert result["ABOVE_200DMA_PCT"].eq(100).all()
    assert result["LEADERSHIP_STATUS"].eq("AVAILABLE").all()
    assert result["TOP5_CONTRIBUTION_SHARE_PCT"].eq(100).all()


def test_missing_scheduled_close_is_partial_and_never_forward_filled():
    dates, prices, members, calendar = make_participation_inputs()
    prices = prices[~(prices["LISTING_ID"].eq("L1") & prices["DATE"].eq(dates[-5]))]
    result = calculate_participation(prices, members, calendar, [dates[-1]])
    main = result[result["LISTING_SEGMENT"].eq("MAIN_BOARD")].iloc[0]
    assert main["ELIGIBLE_20DMA_COUNT"] == 0
    assert pd.isna(main["ABOVE_20DMA_PCT"])
    assert main["BREADTH_20DMA_STATUS"] == "NOT AVAILABLE"
    assert main["LEADERSHIP_STATUS"] == "NOT AVAILABLE"


def test_mixed_price_adjustment_basis_is_not_used_for_breadth_or_leadership():
    dates, prices, members, calendar = make_participation_inputs()
    prices.loc[(prices["LISTING_ID"].eq("L1")) & (prices["DATE"].eq(dates[-10])), "PRICE_ADJUSTMENT_STATUS"] = "ADJUSTED"
    result = calculate_participation(prices, members, calendar, [dates[-1]])
    main = result[result["LISTING_SEGMENT"].eq("MAIN_BOARD")].iloc[0]
    assert main["ELIGIBLE_20DMA_COUNT"] == 0
    assert pd.isna(main["ABOVE_20DMA_PCT"])
    assert main["LEADERSHIP_STATUS"] == "NOT AVAILABLE"


def test_unverified_price_rows_and_unverified_membership_are_excluded():
    dates, prices, members, calendar = make_participation_inputs()
    prices.loc[prices["LISTING_ID"].eq("L1"), "VERIFICATION_STATUS"] = "PENDING_VERIFICATION"
    members.loc[members["LISTING_ID"].eq("L2"), "VERIFICATION_STATUS"] = "PENDING_VERIFICATION"
    result = calculate_participation(prices, members, calendar, [dates[-1]])
    assert len(result) == 1
    assert result.iloc[0]["VERIFIED_CONSTITUENT_COUNT"] == 1
    assert pd.isna(result.iloc[0]["ABOVE_20DMA_PCT"])


def test_effective_membership_boundaries_are_inclusive():
    dates, prices, members, calendar = make_participation_inputs()
    members = members[members["LISTING_ID"].eq("L1")].copy()
    members["EFFECTIVE_FROM"] = dates[-1]
    members["EFFECTIVE_TO"] = dates[-1]
    result = calculate_participation(prices, members, calendar, [dates[-2], dates[-1]])
    assert result["AS_OF_DATE"].tolist() == [dates[-1].date().isoformat()]


def test_duplicate_verified_calendar_sessions_are_rejected():
    dates, prices, members, calendar = make_participation_inputs()
    calendar = pd.concat([calendar, calendar.iloc[[-1]]], ignore_index=True)
    with pytest.raises(ValueError, match="Duplicate verified EXCHANGE/SESSION_DATE"):
        calculate_participation(prices, members, calendar, [dates[-1]])


def test_duplicate_listing_membership_for_same_security_is_rejected():
    dates, prices, members, calendar = make_participation_inputs()
    duplicate = members.iloc[[0]].copy()
    duplicate["LISTING_ID"] = "L1-DUPLICATE"
    members = pd.concat([members, duplicate], ignore_index=True)
    with pytest.raises(ValueError, match="Overlapping effective-dated membership"):
        calculate_participation(prices, members, calendar, [dates[-1]])


def test_missing_membership_produces_explicit_unavailable_rows_not_zero():
    index_master = make_index_history(3)
    unavailable = unavailable_history(index_master)
    complete = add_missing_group_rows(pd.DataFrame(columns=unavailable.columns), index_master)
    assert not complete.empty
    assert complete["BREADTH_20DMA_STATUS"].eq("NOT AVAILABLE").all()
    assert complete["ABOVE_20DMA_PCT"].isna().all()
    assert complete["DATA_REASON"].str.contains("VERIFIED EFFECTIVE-DATED").all()


def test_historical_calculation_is_deterministic_across_repeated_runs():
    master = make_index_history(70)
    first = calculate_history(master)
    second = calculate_history(master)
    pd.testing.assert_frame_equal(first, second)


def test_sme_prices_and_memberships_are_excluded_from_main_board_breadth():
    dates, prices, members, calendar = make_participation_inputs()
    result = calculate_participation(prices, members, calendar, [dates[-1]])
    assert set(result["LISTING_SEGMENT"]) == {"MAIN_BOARD"}

def test_unresolved_exchange_calendar_gap_blocks_later_breadth_values():
    dates, prices, members, calendar = make_participation_inputs()
    missing = dates[-10]
    calendar.loc[calendar["SESSION_DATE"].eq(missing), "SESSION_STATUS"] = "UNKNOWN"
    calendar.loc[calendar["SESSION_DATE"].eq(missing), "VERIFICATION_STATUS"] = "PENDING_VERIFICATION"
    result = calculate_participation(prices, members, calendar, [dates[-1]])
    main = result[result["LISTING_SEGMENT"].eq("MAIN_BOARD")].iloc[0]
    assert pd.isna(main["ABOVE_20DMA_PCT"])
    assert main["BREADTH_20DMA_STATUS"] == "NOT AVAILABLE"
    assert main["LEADERSHIP_STATUS"] == "NOT AVAILABLE"
    assert main["DATA_REASON"] == "UNRESOLVED EXCHANGE CALENDAR DATE"
