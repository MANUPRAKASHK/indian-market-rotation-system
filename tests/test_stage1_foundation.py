import pandas as pd

import pytest

from scripts.data_foundation import (
    adjust_prices_asof,
    calculate_coverage,
    import_price_files,
    validate_security_master,
    validate_trading_calendar,
)
from scripts.import_index_files import import_index_files


def security_master():
    return pd.DataFrame([
        {"SECURITY_ID": "SEC1", "LISTING_ID": "NSE1", "ISIN": "INE000A01000", "EXCHANGE": "NSE",
         "LISTING_SEGMENT": "MAIN_BOARD", "EXCHANGE_SECURITY_CODE": "AAA", "SYMBOL": "AAA",
         "SERIES": "EQ", "COMPANY_NAME": "A Ltd", "EFFECTIVE_FROM": "2020-01-01", "EFFECTIVE_TO": "",
         "LISTING_STATUS": "ACTIVE", "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "official fixture"},
        {"SECURITY_ID": "SEC1", "LISTING_ID": "BSE1", "ISIN": "INE000A01000", "EXCHANGE": "BSE",
         "LISTING_SEGMENT": "MAIN_BOARD", "EXCHANGE_SECURITY_CODE": "500001", "SYMBOL": "AAA",
         "SERIES": "A", "COMPANY_NAME": "A Ltd", "EFFECTIVE_FROM": "2022-01-01", "EFFECTIVE_TO": "",
         "LISTING_STATUS": "ACTIVE", "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "official fixture"},
    ])


def test_dual_listing_keeps_exchange_listing_identity_separate():
    result = validate_security_master(security_master())
    assert result["SECURITY_ID"].nunique() == 1
    assert result["LISTING_ID"].nunique() == 2
    assert set(result["EXCHANGE"]) == {"NSE", "BSE"}


def test_overlapping_listing_effective_rows_rejected():
    master = security_master()
    extra = master.iloc[[0]].copy()
    extra["SYMBOL"] = "NEW"
    extra["EFFECTIVE_FROM"] = "2021-01-01"
    master = pd.concat([master, extra], ignore_index=True)
    with pytest.raises(ValueError, match="Overlapping LISTING_ID"):
        validate_security_master(master)


def test_price_import_matches_exchange_code_and_quarantines_ambiguous_or_unverified(tmp_path):
    source = tmp_path / "eod.csv"
    pd.DataFrame([
        {"DATE": "2026-01-02", "SECURITY_CODE": "AAA", "SYMBOL": "AAA", "SERIES": "EQ", "CLOSE": 10},
        {"DATE": "2026-01-02", "SECURITY_CODE": "UNKNOWN", "SYMBOL": "X", "SERIES": "EQ", "CLOSE": 5},
    ]).to_csv(source, index=False)
    prices, rejected, manifest = import_price_files([source], "NSE", security_master())
    assert len(prices) == 1
    assert prices.iloc[0]["LISTING_ID"] == "NSE1"
    assert prices.iloc[0]["PRICE_ADJUSTMENT_STATUS"] == "UNKNOWN"
    assert len(rejected) == 1
    assert rejected.iloc[0]["REASON"] == "NO EFFECTIVE SECURITY MASTER MATCH"
    assert manifest.iloc[0]["ACCEPTED_COUNT"] == 1


def test_udiff_nse_and_legacy_bse_headers_normalize_without_symbol_inference(tmp_path):
    nse = tmp_path / "udiff.csv"
    pd.DataFrame([{"TradDt": "2026-01-02", "FinInstrmId": "AAA", "ISIN": "INE000A01000",
                   "TckrSymb": "AAA", "SctySrs": "EQ", "OpnPric": 9, "HghPric": 11,
                   "LwPric": 8, "ClsPric": 10, "TtlTradgVol": 100}]).to_csv(nse, index=False)
    prices, rejected, _ = import_price_files([nse], "NSE", security_master())
    assert rejected.empty
    assert prices.iloc[0]["LISTING_ID"] == "NSE1"
    assert prices.iloc[0]["VOLUME"] == 100

    bse = tmp_path / "bse.csv"
    pd.DataFrame([{"TRADING_DATE": "2026-01-02", "SC_CODE": "500001", "ISIN_CODE": "INE000A01000",
                   "OPEN": 9, "HIGH": 11, "LOW": 8, "CLOSE": 10, "NO_OF_SHRS": 200}]).to_csv(bse, index=False)
    prices, rejected, _ = import_price_files([bse], "BSE", security_master())
    assert rejected.empty
    assert prices.iloc[0]["LISTING_ID"] == "BSE1"
    assert prices.iloc[0]["SYMBOL"] == "AAA"  # sourced from the verified listing record


def test_symbol_and_series_alone_are_not_accepted_as_security_identity(tmp_path):
    source = tmp_path / "ambiguous.csv"
    pd.DataFrame([{"DATE": "2026-01-02", "SYMBOL": "AAA", "SERIES": "EQ", "CLOSE": 10}]).to_csv(source, index=False)
    prices, rejected, _ = import_price_files([source], "NSE", security_master())
    assert prices.empty
    assert rejected.iloc[0]["REASON"] == "NO AUTHORITATIVE LISTING KEY"


def test_corrected_price_source_requires_explicit_reprocess_and_preserves_old_value(tmp_path):
    source = tmp_path / "daily.csv"
    row = {"DATE": "2026-01-02", "SECURITY_CODE": "AAA", "SYMBOL": "AAA", "SERIES": "EQ",
           "OPEN": 9, "HIGH": 11, "LOW": 8, "CLOSE": 10, "VOLUME": 100}
    pd.DataFrame([row]).to_csv(source, index=False)
    original, _, _ = import_price_files([source], "NSE", security_master())

    row["CLOSE"] = 12
    row["HIGH"] = 12
    pd.DataFrame([row]).to_csv(source, index=False)
    without_replace, quarantined, _ = import_price_files([source], "NSE", security_master(), original)
    assert without_replace.iloc[0]["CLOSE"] == 10
    assert quarantined["REASON"].eq("CONFLICTING CLOSE FOR TRADE_DATE/LISTING_ID").all()

    corrected, quarantined, manifest = import_price_files(
        [source], "NSE", security_master(), original, replace_sources=[source.name]
    )
    assert quarantined.empty
    assert corrected.iloc[0]["CLOSE"] == 12
    assert manifest.iloc[0]["STATUS"] == "REPROCESSED"


def test_corrected_price_batch_with_internal_conflict_fails_closed(tmp_path):
    source = tmp_path / "bad-correction.csv"
    baseline = {"DATE": "2026-01-02", "SECURITY_CODE": "AAA", "OPEN": 9,
                "HIGH": 11, "LOW": 8, "CLOSE": 10, "VOLUME": 100}
    pd.DataFrame([baseline]).to_csv(source, index=False)
    previous, _, _ = import_price_files([source], "NSE", security_master())
    rows = [
        {"DATE": "2026-01-02", "SECURITY_CODE": "AAA", "OPEN": 9, "HIGH": 11, "LOW": 8, "CLOSE": 10, "VOLUME": 100},
        {"DATE": "2026-01-02", "SECURITY_CODE": "AAA", "OPEN": 9, "HIGH": 12, "LOW": 8, "CLOSE": 12, "VOLUME": 100},
    ]
    pd.DataFrame(rows).to_csv(source, index=False)
    with pytest.raises(ValueError, match="conflicting rows"):
        import_price_files([source], "NSE", security_master(), previous, replace_sources=[source.name])
    assert previous.iloc[0]["CLOSE"] == 10


def test_conflicting_duplicate_price_is_quarantined_not_selected(tmp_path):
    master = security_master()
    rows = pd.DataFrame([
        {"TRADE_DATE": "2026-01-02", "SECURITY_ID": "SEC1", "LISTING_ID": "NSE1", "ISIN": "INE000A01000",
         "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD", "EXCHANGE_SECURITY_CODE": "AAA", "SYMBOL": "AAA",
         "SERIES": "EQ", "CLOSE": 10, "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED", "VERIFICATION_STATUS": "VERIFIED"},
        {"TRADE_DATE": "2026-01-02", "SECURITY_ID": "SEC1", "LISTING_ID": "NSE1", "ISIN": "INE000A01000",
         "EXCHANGE": "NSE", "LISTING_SEGMENT": "MAIN_BOARD", "EXCHANGE_SECURITY_CODE": "AAA", "SYMBOL": "AAA",
         "SERIES": "EQ", "CLOSE": 11, "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED", "VERIFICATION_STATUS": "VERIFIED"},
    ])
    # Existing normalized rows and new source rows share the same key.
    new = rows.iloc[[0]].copy()
    from scripts.data_foundation import import_price_files
    path = tmp_path / "corrected.csv"
    new.rename(columns={"TRADE_DATE": "DATE"}).to_csv(path, index=False)
    prices, quarantine, _ = import_price_files([path], "NSE", master, rows)
    assert prices.empty
    assert quarantine["REASON"].eq("CONFLICTING CLOSE FOR TRADE_DATE/LISTING_ID").all()


def test_calendar_does_not_infer_holiday_from_absence_and_coverage_counts_missing_prices():
    calendar = pd.DataFrame([
        {"EXCHANGE": "NSE", "SESSION_DATE": "2026-01-02", "SESSION_STATUS": "OPEN",
         "SOURCE": "official calendar", "VERIFICATION_STATUS": "VERIFIED"},
        {"EXCHANGE": "NSE", "SESSION_DATE": "2026-01-03", "SESSION_STATUS": "HOLIDAY",
         "SOURCE": "official calendar", "VERIFICATION_STATUS": "VERIFIED"},
    ])
    cal = validate_trading_calendar(calendar)
    prices = pd.DataFrame(columns=["TRADE_DATE", "LISTING_ID", "EXCHANGE", "LISTING_SEGMENT", "CLOSE",
                                   "PRICE_ADJUSTMENT_STATUS", "VERIFICATION_STATUS"])
    report = calculate_coverage(prices, security_master(), cal)
    nse_main = report[(report["EXCHANGE"] == "NSE") & (report["LISTING_SEGMENT"] == "MAIN_BOARD")].iloc[0]
    assert nse_main["OPEN_CALENDAR_SESSIONS"] == 1
    assert nse_main["MISSING_PRICE_OBSERVATIONS"] == 1
    assert report.loc[report["EXCHANGE"] == "BSE", "CALENDAR_VERIFICATION_STATUS"].eq("NOT AVAILABLE").all()


def test_corporate_action_factor_is_applied_only_to_verified_pre_ex_date_history():
    prices = pd.DataFrame([
        {"TRADE_DATE": "2025-12-31", "LISTING_ID": "L1", "OPEN": 100, "HIGH": 105, "LOW": 99,
         "CLOSE": 104, "VOLUME": 1000, "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED"},
        {"TRADE_DATE": "2026-01-02", "LISTING_ID": "L1", "OPEN": 52, "HIGH": 54, "LOW": 50,
         "CLOSE": 53, "VOLUME": 2000, "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED"},
    ])
    actions = pd.DataFrame([{"SECURITY_ID": "SEC1", "LISTING_ID": "L1", "ACTION_TYPE": "SPLIT",
                             "EX_DATE": "2026-01-02", "ADJUSTMENT_FACTOR": .5,
                             "SOURCE": "official fixture", "VERIFICATION_STATUS": "VERIFIED"}])
    adjusted = adjust_prices_asof(prices, actions, "2026-01-02")
    assert adjusted.iloc[0]["CLOSE"] == 52
    assert adjusted.iloc[0]["VOLUME"] == 2000
    assert adjusted.iloc[1]["CLOSE"] == 53
    assert adjusted["PRICE_ADJUSTMENT_STATUS"].eq("ADJUSTED").all()


def test_unverified_corporate_action_does_not_adjust_prices():
    prices = pd.DataFrame([{"TRADE_DATE": "2025-12-31", "LISTING_ID": "L1", "CLOSE": 100,
                            "PRICE_ADJUSTMENT_STATUS": "UNADJUSTED"}])
    actions = pd.DataFrame([{"SECURITY_ID": "SEC1", "LISTING_ID": "L1", "ACTION_TYPE": "SPLIT",
                             "EX_DATE": "2026-01-02", "ADJUSTMENT_FACTOR": .5,
                             "SOURCE": "unverified", "VERIFICATION_STATUS": "PENDING_VERIFICATION"}])
    adjusted = adjust_prices_asof(prices, actions, "2026-01-03")
    assert adjusted.iloc[0]["CLOSE"] == 100
    assert adjusted.iloc[0]["PRICE_ADJUSTMENT_STATUS"] == "UNADJUSTED"


def test_index_file_import_preserves_existing_contract_and_quarantines_conflicts(tmp_path):
    path = tmp_path / "index.csv"
    pd.DataFrame([
        {"DATE": "2026-01-02", "INDEX_NAME": "Nifty 500", "OPEN": 100, "HIGH": 105,
         "LOW": 99, "CLOSE": 104, "CATEGORY": "Broad"},
        {"DATE": "2026-01-02", "INDEX_NAME": "Nifty 500", "OPEN": 100, "HIGH": 106,
         "LOW": 99, "CLOSE": 105, "CATEGORY": "Broad"},
    ]).to_csv(path, index=False)
    result, quarantine, manifest = import_index_files([path])
    assert result.empty
    assert quarantine["REASON"].eq("CONFLICTING CLOSE FOR DATE/INDEX").all()
    assert manifest.iloc[0]["ACCEPTED_COUNT"] == 2


def test_official_index_report_aliases_are_accepted(tmp_path):
    source = tmp_path / "nse-index.csv"
    pd.DataFrame([{"TIMESTAMP": "2026-01-02", "Index Name": "Nifty 500",
                   "Open Index Val": 100, "High Index Val": 105,
                   "Low Index Val": 99, "Close Index Val": 104,
                   "Index Type": "Broad"}]).to_csv(source, index=False)
    result, quarantine, manifest = import_index_files([source])
    assert quarantine.empty
    assert result.columns.tolist() == ["DATE", "INDEX", "PREV_CLOSE", "OPEN", "HIGH", "LOW", "CLOSE",
                                      "HI_52_WK", "LO_52_WK", "CATEGORY"]
    assert result.iloc[0]["INDEX"] == "Nifty 500"
    assert result.iloc[0]["CLOSE"] == 104
    assert manifest.iloc[0]["ACCEPTED_COUNT"] == 1


def test_index_conflict_preserves_prior_row_and_explicit_correction_replaces_it(tmp_path):
    source = tmp_path / "index-correction.csv"
    pd.DataFrame([{"DATE": "2026-01-02", "INDEX": "Nifty 500", "CLOSE": 101}]).to_csv(source, index=False)
    existing = pd.DataFrame([{"DATE": "2026-01-02", "INDEX": "Nifty 500", "CLOSE": 100,
                              "CATEGORY": "Broad"}])
    result, quarantine, _ = import_index_files([source], existing)
    assert result.iloc[0]["CLOSE"] == 100
    assert quarantine["REASON"].eq("CONFLICTING CLOSE FOR DATE/INDEX").all()

    corrected, quarantine, _ = import_index_files([source], existing, replace_observations=True)
    assert quarantine.empty
    assert corrected.iloc[0]["CLOSE"] == 101


def test_index_correction_batch_with_internal_conflict_fails_closed(tmp_path):
    source = tmp_path / "bad-index-correction.csv"
    pd.DataFrame([
        {"DATE": "2026-01-02", "INDEX": "Nifty 500", "CLOSE": 101},
        {"DATE": "2026-01-02", "INDEX": "Nifty 500", "CLOSE": 102},
    ]).to_csv(source, index=False)
    existing = pd.DataFrame([{"DATE": "2026-01-02", "INDEX": "Nifty 500", "CLOSE": 100,
                              "CATEGORY": "Broad"}])
    with pytest.raises(ValueError, match="replacement index batch"):
        import_index_files([source], existing, replace_observations=True)


def test_price_import_excludes_sme_until_main_board_scope_is_enabled(tmp_path):
    master = security_master()
    sme = master.iloc[[0]].copy()
    sme["SECURITY_ID"] = "SMESEC"
    sme["LISTING_ID"] = "NSE_SME"
    sme["LISTING_SEGMENT"] = "SME"
    sme["EXCHANGE_SECURITY_CODE"] = "SME001"
    sme["SYMBOL"] = "SMECO"
    master = pd.concat([master, sme], ignore_index=True)

    source = tmp_path / "sme.csv"
    pd.DataFrame([{
        "DATE": "2026-01-02", "SECURITY_CODE": "SME001", "SYMBOL": "SMECO",
        "SERIES": "SM", "CLOSE": 10
    }]).to_csv(source, index=False)

    prices, rejected, _ = import_price_files([source], "NSE", master)
    assert prices.empty
    assert rejected.iloc[0]["REASON"] == "LISTING SEGMENT EXCLUDED FROM CURRENT IMPORT SCOPE"


def test_effective_date_intervals_allow_adjacent_non_overlapping_listing_rows():
    master = security_master()
    first = master.iloc[[0]].copy()
    first["EFFECTIVE_TO"] = "2022-01-01"
    second = first.copy()
    second["EFFECTIVE_FROM"] = "2022-01-01"
    second["EFFECTIVE_TO"] = ""
    second["SYMBOL"] = "AAA2"
    result = validate_security_master(pd.concat([first, second, master.iloc[[1]]], ignore_index=True))
    assert len(result[result["LISTING_ID"] == "NSE1"]) == 2


def test_bse_udiff_source_validator_accepts_main_board_style_report():
    from datetime import date
    from scripts.validate_bse_bhavcopy_source import validate_report_bytes

    source = pd.DataFrame([{
        "TradDt": "2026-12-10", "FinInstrmId": "500001", "ISIN": "INE000A01000",
        "TckrSymb": "AAA", "SctySrs": "A", "OpnPric": 9, "HghPric": 11,
        "LwPric": 8, "ClsPric": 10, "TtlTradgVol": 200
    }]).to_csv(index=False).encode()
    report = validate_report_bytes(source, date(2026, 12, 10))
    assert report["rows"] == 1
    assert report["rows_with_code_isin_positive_close"] == 1
    assert report["isin_coverage_pct"] == 100.0


def test_bse_udiff_source_validator_rejects_wrong_report_date():
    from datetime import date
    from scripts.validate_bse_bhavcopy_source import validate_report_bytes

    source = pd.DataFrame([{
        "TradDt": "2026-12-09", "FinInstrmId": "500001", "ISIN": "INE000A01000",
        "TckrSymb": "AAA", "SctySrs": "A", "OpnPric": 9, "HghPric": 11,
        "LwPric": 8, "ClsPric": 10, "TtlTradgVol": 200
    }]).to_csv(index=False).encode()
    with pytest.raises(ValueError, match="Report date mismatch"):
        validate_report_bytes(source, date(2026, 12, 10))


def test_bse_scrip_master_validator_accepts_csv_and_reports_groups_without_classifying():
    from scripts.validate_bse_scrip_master_source import validate_master_bytes

    source = pd.DataFrame([{
        "Scrip Code": "500001", "Instrument Code": "AAA", "Group Name": "A",
        "Scrip Name": "A Limited", "ISIN CODE": "INE000A01000",
        "Security Type Flag": "EQ", "Instrument Type": "E",
        "Instrument status flag": "A",
    }]).to_csv(index=False).encode()
    report = validate_master_bytes(source)
    assert report["rows"] == 1
    assert report["rows_with_numeric_scrip_code"] == 1
    assert report["security_type_counts"] == {"EQ": 1}
    assert report["settlement_group_counts"] == {"A": 1}


def test_bse_scrip_master_validator_accepts_zip_in_memory():
    import io
    import zipfile
    from scripts.validate_bse_scrip_master_source import validate_master_bytes

    source = pd.DataFrame([{
        "Scrip Code": "500001", "Instrument Code": "AAA", "Group Name": "A",
        "Scrip Name": "A Limited", "ISIN CODE": "INE000A01000",
        "Security Type Flag": "EQ",
    }]).to_csv(index=False).encode()
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("BSE_EQ_SCRIP_11122026.csv", source)
    report = validate_master_bytes(archive.getvalue())
    assert report["member"] == "BSE_EQ_SCRIP_11122026.csv"
    assert report["rows"] == 1


def test_bse_scrip_master_validator_rejects_missing_identity_fields():
    from scripts.validate_bse_scrip_master_source import validate_master_bytes

    source = pd.DataFrame([{
        "Scrip Code": "500001", "Instrument Code": "AAA",
        "Group Name": "A", "Scrip Name": "A Limited",
    }]).to_csv(index=False).encode()
    with pytest.raises(ValueError, match="missing required fields"):
        validate_master_bytes(source)


def test_bse_scrip_master_validator_rejects_duplicate_scrip_codes():
    from scripts.validate_bse_scrip_master_source import validate_master_bytes

    source = pd.DataFrame([
        {"Scrip Code": "500001", "Instrument Code": "AAA", "Group Name": "A",
         "Scrip Name": "A Limited", "ISIN CODE": "INE000A01000", "Security Type Flag": "EQ"},
        {"Scrip Code": "500001", "Instrument Code": "BBB", "Group Name": "B",
         "Scrip Name": "B Limited", "ISIN CODE": "INE111A01011", "Security Type Flag": "EQ"},
    ]).to_csv(index=False).encode()
    with pytest.raises(ValueError, match="Duplicate Scrip Code"):
        validate_master_bytes(source)


def test_bse_current_udiff_scrip_master_field_names_are_recognised():
    from scripts.validate_bse_scrip_master_source import validate_master_bytes

    source = pd.DataFrame([{
        "FinInstrmId": "500001", "TckrSymb": "AAA", "SctySrs": "A",
        "FinInstrmNm": "A Limited", "ISIN": "INE000A01000",
        "SctyTpFlg": "EQ", "SctyStsNrmlMkt": "A", "InstrmTp": "E",
        "FinInstrmTp": "STK", "Sgmt": "E",
    }]).to_csv(index=False).encode()
    report = validate_master_bytes(source)
    assert report["rows"] == 1
    assert report["rows_with_numeric_scrip_code"] == 1
    assert report["rows_with_valid_12_character_isin"] == 1
    assert report["series_counts"] == {"A": 1}
    assert report["normal_market_status_counts"] == {"A": 1}
    assert report["segment_counts"] == {"E": 1}


def test_bse_scrip_master_uses_sme_series_only_as_conservative_exclusion_screen():
    from scripts.validate_bse_scrip_master_source import validate_master_bytes

    source = pd.DataFrame([
        {"FinInstrmId": "500001", "TckrSymb": "AAA", "SctySrs": "A",
         "FinInstrmNm": "A Limited", "ISIN": "INE000A01000", "SctyTpFlg": "EQ"},
        {"FinInstrmId": "500002", "TckrSymb": "BBB", "SctySrs": "M",
         "FinInstrmNm": "B Limited", "ISIN": "INE111A01011", "SctyTpFlg": "EQ"},
        {"FinInstrmId": "500003", "TckrSymb": "BOND", "SctySrs": "M",
         "FinInstrmNm": "Bond Issuer", "ISIN": "INE222A01022", "SctyTpFlg": "DB"},
    ]).to_csv(index=False).encode()
    report = validate_master_bytes(source)
    assert report["equity_security_rows"] == 2
    assert report["equity_rows_in_bse_sme_series_codes_m_mt_ms_ts"] == 1
    assert report["equity_rows_outside_bse_sme_series_codes"] == 1
    assert report["equity_mainboard_candidates_with_valid_isin"] == 1
    assert report["equity_mainboard_candidates_missing_or_invalid_isin"] == 0
    assert report["segment_screen_rule"].startswith("M/MT/MS/TS excluded")


def test_security_master_allows_effective_dated_sme_to_main_board_migration():
    master = security_master()
    nse_listing = master.iloc[[0]].copy()
    nse_listing["LISTING_SEGMENT"] = "SME"
    nse_listing["EFFECTIVE_TO"] = "2022-01-01"
    migrated = nse_listing.copy()
    migrated["LISTING_SEGMENT"] = "MAIN_BOARD"
    migrated["EFFECTIVE_FROM"] = "2022-01-01"
    migrated["EFFECTIVE_TO"] = ""
    result = validate_security_master(pd.concat([nse_listing, migrated, master.iloc[[1]]], ignore_index=True))
    history = result[result["LISTING_ID"] == "NSE1"].sort_values("EFFECTIVE_FROM")
    assert history["LISTING_SEGMENT"].tolist() == ["SME", "MAIN_BOARD"]
    assert history["EFFECTIVE_TO"].iloc[0] == pd.Timestamp("2022-01-01")
    assert pd.isna(history["EFFECTIVE_TO"].iloc[1])



def test_bse_nse_security_master_reconciliation_matches_only_unique_isin():
    from scripts.reconcile_bse_nse_security_masters import build_reconciliation

    bse = pd.DataFrame([
        {"FinInstrmId": "500001", "TckrSymb": "AAA", "FinInstrmNm": "A Limited",
         "ISIN": "INE000A01000", "SctySrs": "A", "SctyTpFlg": "EQ",
         "SctyStsNrmlMkt": "A", "ListgDt": "20200101", "RmvlDt": ""},
        {"FinInstrmId": "500002", "TckrSymb": "BBB", "FinInstrmNm": "B Limited",
         "ISIN": "INE111A01011", "SctySrs": "A", "SctyTpFlg": "EQ",
         "SctyStsNrmlMkt": "A", "ListgDt": "20200101", "RmvlDt": ""},
        {"FinInstrmId": "500003", "TckrSymb": "SME", "FinInstrmNm": "SME Limited",
         "ISIN": "INE222A01022", "SctySrs": "M", "SctyTpFlg": "EQ"},
    ])
    nse = pd.DataFrame([
        {"TckrSymb": "AAA", "FinInstrmNm": "A Limited", "ISIN": "INE000A01000",
         "SctySrs": "EQ", "SctyTp": "0", "SctyStsNrmlMkt": "A"},
        {"TckrSymb": "CCC", "FinInstrmNm": "C Limited", "ISIN": "INE333A01033",
         "SctySrs": "EQ", "SctyTp": "0", "SctyStsNrmlMkt": "A"},
        {"TckrSymb": "AAA_SME", "FinInstrmNm": "A SME", "ISIN": "INE000A01000",
         "SctySrs": "SM", "SctyTp": "0"},
        {"TckrSymb": "AAA_DEBT", "FinInstrmNm": "A Debt", "ISIN": "INE000A01000",
         "SctySrs": "EQ", "SctyTp": "2"},
    ])
    matched, quarantine, summary = build_reconciliation(
        bse, nse, "SCRIP/BSE_EQ_SCRIP_10122026.csv", list(nse.columns)
    )
    assert matched["BSE_SCRIP_CODE"].tolist() == ["500001", "500002"]
    assert matched.iloc[0]["RECONCILIATION_STATUS"] == "ISIN_MATCHED_TO_NSE_REFERENCE"
    assert matched.iloc[1]["RECONCILIATION_STATUS"] == "BSE_CANDIDATE_NOT_FOUND_IN_NSE_REFERENCE"
    assert matched["VERIFICATION_STATUS"].eq("PENDING_VERIFICATION").all()
    assert matched["SECURITY_ID"].eq("").all()
    assert len(quarantine) == 1
    assert quarantine.iloc[0]["QUARANTINE_REASON"] == "SME_SERIES_HELD_OUT"
    assert summary["isin_matched_candidates"] == 1


def test_bse_nse_security_master_reconciliation_flags_duplicate_isin_ambiguity():
    from scripts.reconcile_bse_nse_security_masters import build_reconciliation

    bse = pd.DataFrame([
        {"FinInstrmId": "500001", "TckrSymb": "AAA", "FinInstrmNm": "A Limited",
         "ISIN": "INE000A01000", "SctySrs": "A", "SctyTpFlg": "EQ"},
        {"FinInstrmId": "500002", "TckrSymb": "AAA2", "FinInstrmNm": "A Limited",
         "ISIN": "INE000A01000", "SctySrs": "A", "SctyTpFlg": "EQ"},
    ])
    nse = pd.DataFrame([{"TckrSymb": "AAA", "FinInstrmNm": "A Limited",
                         "ISIN": "INE000A01000", "SctySrs": "EQ", "SctyTp": "0"}])
    matched, _, summary = build_reconciliation(bse, nse, "BSE_EQ_SCRIP.csv", list(nse.columns))
    assert matched["RECONCILIATION_STATUS"].eq("AMBIGUOUS_DUPLICATE_BSE_ISIN").all()
    assert summary["ambiguous_candidates"] == 2


def test_bse_nse_security_master_reconciliation_flags_duplicate_nse_isin():
    from scripts.reconcile_bse_nse_security_masters import build_reconciliation

    bse = pd.DataFrame([{"FinInstrmId": "500001", "TckrSymb": "AAA",
                         "FinInstrmNm": "A Limited", "ISIN": "INE000A01000",
                         "SctySrs": "A", "SctyTpFlg": "EQ"}])
    nse = pd.DataFrame([
        {"TckrSymb": "AAA", "FinInstrmNm": "A Limited", "ISIN": "INE000A01000", "SctySrs": "EQ", "SctyTp": "0"},
        {"TckrSymb": "AAA2", "FinInstrmNm": "Different Issuer", "ISIN": "INE000A01000", "SctySrs": "BE", "SctyTp": "0"},
    ])
    matched, _, _ = build_reconciliation(bse, nse, "BSE_EQ_SCRIP.csv", list(nse.columns))
    assert matched.iloc[0]["RECONCILIATION_STATUS"] == "AMBIGUOUS_DUPLICATE_NSE_ISIN"


def test_exchange_master_normalizer_deduplicates_equivalent_header_aliases():
    from scripts.reconcile_bse_nse_security_masters import normalize

    frame = pd.DataFrame([["500001", "500001", "AAA"]], columns=["FinInstrmId", "Scrip Code", "TckrSymb"])
    result = normalize(frame)
    assert result.columns.tolist().count("CODE") == 1
    assert result.iloc[0]["CODE"] == "500001"


def test_nse_multiple_mainboard_series_for_same_security_collapse_to_one_isin_identity():
    from scripts.reconcile_bse_nse_security_masters import build_reconciliation

    bse = pd.DataFrame([{"FinInstrmId": "500001", "TckrSymb": "AAA",
                         "FinInstrmNm": "A Limited", "ISIN": "INE000A01000",
                         "SctySrs": "A", "SctyTpFlg": "EQ"}])
    nse = pd.DataFrame([
        {"TckrSymb": "AAA", "FinInstrmNm": "A Limited", "ISIN": "INE000A01000",
         "SctySrs": "EQ", "SctyTp": "0", "ElgbltyNrmlMkt": "1"},
        {"TckrSymb": "AAA", "FinInstrmNm": "A Limited", "ISIN": "INE000A01000",
         "SctySrs": "BE", "SctyTp": "0", "ElgbltyNrmlMkt": "0"},
    ])
    matched, _, summary = build_reconciliation(bse, nse, "BSE_EQ_SCRIP.csv", list(nse.columns))
    assert matched.iloc[0]["RECONCILIATION_STATUS"] == "ISIN_MATCHED_TO_NSE_REFERENCE"
    assert matched.iloc[0]["NSE_SYMBOL"] == "AAA"
    assert summary["nse_unique_isins"] == 1
