import json

import pandas as pd
import pytest

from scripts.operational_readiness import evaluate_readiness


def _base(root, *, with_prices=False, with_master=False, with_calendar=False, with_fundamentals=False):
    data = root / "data"
    (data / "reference").mkdir(parents=True, exist_ok=True)
    (data / "normalized").mkdir(parents=True, exist_ok=True)
    dates = pd.bdate_range("2025-01-01", periods=260)
    pd.DataFrame({
        "DATE": dates, "INDEX": ["Nifty 500"] * len(dates), "CLOSE": [1000 + i for i in range(len(dates))]
    }).to_csv(data / "index_master.csv", index=False)
    if with_master:
        pd.DataFrame([
            {"SECURITY_ID": "S1", "LISTING_ID": "L1", "ISIN": "INE000A01000",
             "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD",
             "EXCHANGE_SECURITY_CODE": "100", "SYMBOL": "TEST", "SERIES": "EQ",
             "COMPANY_NAME": "Test Ltd", "EFFECTIVE_FROM": "2020-01-01",
             "EFFECTIVE_TO": "", "LISTING_STATUS": "ACTIVE",
             "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "synthetic-test"},
            {"SECURITY_ID": "S1", "LISTING_ID": "B1", "ISIN": "INE000A01000",
             "EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD",
             "EXCHANGE_SECURITY_CODE": "500001", "SYMBOL": "TEST", "SERIES": "A",
             "COMPANY_NAME": "Test Ltd", "EFFECTIVE_FROM": "2020-01-01",
             "EFFECTIVE_TO": "", "LISTING_STATUS": "ACTIVE",
             "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "synthetic-test"}
        ]).to_csv(data / "reference" / "security_master.csv", index=False)
    if with_calendar:
        rows = []
        for exchange in ("NSE", "BSE"):
            for date in dates:
                rows.append({"EXCHANGE": exchange, "SESSION_DATE": date,
                             "SESSION_STATUS": "OPEN", "SOURCE": "synthetic-test",
                             "VERIFICATION_STATUS": "VERIFIED"})
        pd.DataFrame(rows).to_csv(data / "reference" / "trading_calendar.csv", index=False)
    if with_prices:
        prices = pd.DataFrame([
            {"TRADE_DATE": dates[-1], "SECURITY_ID": "S1", "LISTING_ID": "L1",
             "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD",
             "OPEN": 10, "HIGH": 11, "LOW": 9, "CLOSE": 10,
             "VOLUME": 100, "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED",
             "PRICE_SOURCE": "synthetic-test", "VERIFICATION_STATUS": "VERIFIED"},
            {"TRADE_DATE": dates[-1], "SECURITY_ID": "S1", "LISTING_ID": "B1",
             "EXCHANGE": "BSE", "LISTING_SEGMENT": "MAIN_BOARD",
             "OPEN": 10, "HIGH": 11, "LOW": 9, "CLOSE": 10,
             "VOLUME": 100, "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED",
             "PRICE_SOURCE": "synthetic-test", "VERIFICATION_STATUS": "VERIFIED"}
        ])
        prices.to_parquet(data / "normalized" / "security_prices.parquet", index=False)
    if with_fundamentals:
        pd.DataFrame([{
            "SECURITY_ID": "S1", "PERIOD_END": "2025-03-31", "PERIOD_TYPE": "FY",
            "PUBLICATION_DATE": "2025-05-01", "SOURCE": "synthetic-test",
            "CURRENCY_UNIT": "INR_CRORE", "CONSOLIDATION_BASIS": "CONSOLIDATED",
            "VERIFICATION_STATUS": "VERIFIED"
        }]).to_csv(data / "reference" / "fundamental_observations.csv", index=False)
    return dates


def test_missing_normalized_store_blocks_only_stock_stage(tmp_path):
    _base(tmp_path)
    report = evaluate_readiness(tmp_path)
    assert report["overall_status"] == "READY_WITH_LIMITATIONS"
    assert report["stage_permissions"]["stage3_index_rotation"] is True
    assert report["stage_permissions"]["stage4_stock_discovery"] is False


def test_empty_normalized_store_is_not_ready(tmp_path):
    _base(tmp_path, with_master=True, with_calendar=True)
    pd.DataFrame(columns=[
        "TRADE_DATE", "SECURITY_ID", "LISTING_ID", "EXCHANGE", "LISTING_SEGMENT",
        "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME", "PRICE_ADJUSTMENT_STATUS",
        "PRICE_SOURCE", "VERIFICATION_STATUS"
    ]).to_parquet(tmp_path / "data/normalized/security_prices.parquet", index=False)
    report = evaluate_readiness(tmp_path)
    assert report["stage_permissions"]["stage4_stock_discovery"] is False
    assert any("empty" in x["detail"].lower() for x in report["checks"])


def test_missing_mandatory_reference_files_skip_stage4(tmp_path):
    _base(tmp_path, with_prices=True)
    report = evaluate_readiness(tmp_path)
    assert report["stage_permissions"]["stage4_stock_discovery"] is False


def test_unverified_security_master_does_not_enable_stage4(tmp_path):
    _base(tmp_path, with_prices=True, with_calendar=True, with_master=True)
    path = tmp_path / "data/reference/security_master.csv"
    frame = pd.read_csv(path)
    frame.loc[0, "VERIFICATION_STATUS"] = "PENDING_VERIFICATION"
    frame.to_csv(path, index=False)
    report = evaluate_readiness(tmp_path)
    assert report["stage_permissions"]["stage4_stock_discovery"] is False


def test_missing_nifty500_history_blocks_stage3(tmp_path):
    _base(tmp_path)
    path = tmp_path / "data/index_master.csv"
    pd.DataFrame({"DATE": ["2025-01-01"], "INDEX": ["Nifty 50"], "CLOSE": [100]}).to_csv(path, index=False)
    report = evaluate_readiness(tmp_path)
    assert report["overall_status"] == "BLOCKED"
    assert report["stage_permissions"]["stage3_index_rotation"] is False


def test_insufficient_index_history_blocks_rs_calculations(tmp_path):
    _base(tmp_path)
    path = tmp_path / "data/index_master.csv"
    pd.DataFrame({"DATE": ["2025-01-01"], "INDEX": ["Nifty 500"], "CLOSE": [100]}).to_csv(path, index=False)
    report = evaluate_readiness(tmp_path)
    assert report["overall_status"] == "BLOCKED"
    assert report["stage_permissions"]["stage3_index_rotation"] is False


def test_price_date_coverage_is_reported_without_date_substitution(tmp_path):
    _base(tmp_path, with_prices=True, with_calendar=True, with_master=True)
    prices = pd.read_parquet(tmp_path / "data/normalized/security_prices.parquet")
    prices.loc[0, "TRADE_DATE"] = pd.Timestamp("2025-01-01")
    prices.to_parquet(tmp_path / "data/normalized/security_prices.parquet", index=False)
    report = evaluate_readiness(tmp_path)
    assert report["stage_permissions"]["stage4_stock_discovery"] is True
    assert report["coverage"]["normalized_price_start"] == "2025-01-01"


def test_conflicting_duplicate_price_observations_block_stage4(tmp_path):
    _base(tmp_path, with_prices=True, with_calendar=True, with_master=True)
    path = tmp_path / "data/normalized/security_prices.parquet"
    prices = pd.read_parquet(path)
    prices = pd.concat([prices, prices], ignore_index=True)
    prices.loc[1, "CLOSE"] = 12
    prices.to_parquet(path, index=False)
    report = evaluate_readiness(tmp_path)
    assert report["stage_permissions"]["stage4_stock_discovery"] is False
    assert any("duplicate" in x["detail"].lower() for x in report["checks"])


def test_missing_optional_classification_or_membership_is_not_blocking(tmp_path):
    _base(tmp_path, with_prices=True, with_calendar=True, with_master=True)
    report = evaluate_readiness(tmp_path)
    assert report["stage_permissions"]["stage4_stock_discovery"] is True
    assert report["overall_status"] == "READY_WITH_LIMITATIONS"


def test_valid_synthetic_dataset_passes_all_stages(tmp_path):
    _base(tmp_path, with_prices=True, with_master=True, with_calendar=True, with_fundamentals=True)
    report = evaluate_readiness(tmp_path)
    assert report["overall_status"] == "READY"
    assert all(report["stage_permissions"].values())


def test_valid_inputs_with_zero_signals_remain_ready(tmp_path):
    _base(tmp_path, with_prices=True, with_master=True, with_calendar=True, with_fundamentals=True)
    report = evaluate_readiness(tmp_path)
    assert report["stage_permissions"]["stage4_stock_discovery"] is True
    # Readiness validates inputs, not the number of signals a strategy later finds.


def test_report_is_json_serializable(tmp_path):
    _base(tmp_path)
    report = evaluate_readiness(tmp_path)
    encoded = json.dumps(report)
    assert '"overall_status"' in encoded


def test_price_rows_outside_effective_listing_dates_block_stage4(tmp_path):
    _base(tmp_path, with_prices=True, with_calendar=True, with_master=True)
    path = tmp_path / "data/reference/security_master.csv"
    master = pd.read_csv(path)
    master.loc[0, "EFFECTIVE_FROM"] = "2026-01-01"
    master.to_csv(path, index=False)
    report = evaluate_readiness(tmp_path)
    assert report["stage_permissions"]["stage4_stock_discovery"] is False
    assert any("effective-dated" in x["detail"] for x in report["checks"])


def test_calendar_must_cover_normalized_price_dates(tmp_path):
    _base(tmp_path, with_prices=True, with_calendar=True, with_master=True)
    path = tmp_path / "data/reference/trading_calendar.csv"
    calendar = pd.read_csv(path)
    calendar = calendar[calendar["SESSION_DATE"] < "2025-12-01"]
    calendar.to_csv(path, index=False)
    report = evaluate_readiness(tmp_path)
    assert report["stage_permissions"]["stage4_stock_discovery"] is False
    assert any(x["name"] == "calendar_price_coverage_NSE" for x in report["checks"])



def test_readiness_reports_the_five_user_project_phases(tmp_path):
    _base(tmp_path)
    report = evaluate_readiness(tmp_path)
    assert set(report["project_phases"]) == {
        "phase1_data_foundation",
        "phase2_market_overview",
        "phase3_sector_rotation",
        "phase4_stock_discovery",
        "phase5_fundamental_analysis",
    }
    assert report["project_phases"]["phase2_market_overview"] == "READY"
    assert report["project_phases"]["phase3_sector_rotation"] == "READY"
    assert report["project_phases"]["phase4_stock_discovery"] == "WAITING_FOR_VERIFIED_STOCK_DATA"
    assert report["stage_permissions"]["stage2_market_overview"] is True
    assert report["stage_permissions"]["stage3_sector_rotation"] is True


def test_all_five_phases_report_ready_with_complete_verified_fixture(tmp_path):
    _base(tmp_path, with_prices=True, with_master=True, with_calendar=True, with_fundamentals=True)
    report = evaluate_readiness(tmp_path)
    assert all(value == "READY" for value in report["project_phases"].values())
    assert all(report["stage_permissions"][key] for key in (
        "stage1_data_foundation", "stage2_market_overview", "stage3_sector_rotation",
        "stage4_stock_discovery", "stage5_fundamental_analysis",
    ))


def test_legacy_nse_history_is_reported_without_marking_normalized_prices_ready(tmp_path):
    _base(tmp_path)
    legacy = pd.DataFrame([
        {"DATE": "2026-11-02", "SYMBOL": "AAA", "SERIES": "EQ", "CLOSE": 10},
        {"DATE": "2026-11-03", "SYMBOL": "AAA", "SERIES": "EQ", "CLOSE": 11},
        {"DATE": "2026-11-03", "SYMBOL": "BBB", "SERIES": "EQ", "CLOSE": 20},
    ])
    legacy.to_csv(tmp_path / "data" / "bhav_master.csv", index=False)
    report = evaluate_readiness(tmp_path)
    assert report["coverage"]["legacy_nse_price_rows"] == 3
    assert report["coverage"]["legacy_nse_sessions"] == 2
    assert report["coverage"]["legacy_nse_start"] == "2026-11-02"
    assert report["coverage"]["legacy_nse_end"] == "2026-11-03"
    assert report["stage_permissions"]["stage4_stock_discovery"] is False


def test_phase1_requires_both_nse_and_bse_main_board_history(tmp_path):
    _base(tmp_path, with_prices=True, with_master=True, with_calendar=True)
    path = tmp_path / "data/normalized/security_prices.parquet"
    prices = pd.read_parquet(path)
    prices = prices[prices["EXCHANGE"].eq("NSE")]
    prices.to_parquet(path, index=False)
    report = evaluate_readiness(tmp_path)
    assert report["stage_permissions"]["stage4_stock_discovery"] is False
    assert report["stage_permissions"]["stage1_data_foundation"] is False
    assert report["project_phases"]["phase1_data_foundation"] == "INCOMPLETE"


def test_empty_legacy_result_preserves_last_known_good_output(tmp_path):
    from scripts.output_safety import write_csv_atomic

    target = tmp_path / "legacy.csv"
    target.write_text("AS_OF_DATE,SYMBOL\n2026-01-02,AAA\n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty data"):
        write_csv_atomic(pd.DataFrame(columns=["AS_OF_DATE", "SYMBOL"]), target,
                         required_columns=["AS_OF_DATE", "SYMBOL"])
    assert target.read_text(encoding="utf-8") == "AS_OF_DATE,SYMBOL\n2026-01-02,AAA\n"


def test_atomic_csv_rejects_duplicate_output_keys_without_replacement(tmp_path):
    from scripts.output_safety import write_csv_atomic

    target = tmp_path / "legacy.csv"
    target.write_text("AS_OF_DATE,SYMBOL\n2026-01-02,AAA\n", encoding="utf-8")
    duplicate = pd.DataFrame([
        {"AS_OF_DATE": "2026-01-03", "SYMBOL": "AAA"},
        {"AS_OF_DATE": "2026-01-03", "SYMBOL": "AAA"},
    ])
    with pytest.raises(ValueError, match="duplicate keys"):
        write_csv_atomic(duplicate, target, required_columns=duplicate.columns,
                         key_columns=["AS_OF_DATE", "SYMBOL"])
    assert "2026-01-02,AAA" in target.read_text(encoding="utf-8")
