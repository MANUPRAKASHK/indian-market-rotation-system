import pandas as pd
import pytest

from scripts.stock_dual_rs import calculate_dual, resolve_index_history_name


def frames(n=130):
    dates = pd.bdate_range("2026-01-01", periods=n)
    master = pd.DataFrame([{
        "isin": "INE000A01000", "company_name": "ABC Limited",
        "nse_symbol": "ABC", "nse_series": "EQ", "segment": "MAIN_BOARD",
    }])
    bhav = pd.DataFrame({"DATE": dates, "SYMBOL": "ABC", "SERIES": "EQ",
                         "CLOSE": [100.0] * (n - 1) + [110.0]})
    index_rows = []
    for name, closes in [
        ("Nifty 500", [100.0] * (n - 1) + [105.0]),
        ("Nifty Chemicals", [100.0] * (n - 1) + [102.0]),
        ("Nifty India Defence", [100.0] * (n - 1) + [103.0]),
    ]:
        index_rows.extend({"DATE": d, "INDEX": name, "CLOSE": c}
                          for d, c in zip(dates, closes))
    indices = pd.DataFrame(index_rows)
    mappings = pd.DataFrame([
        {"isin": "INE000A01000", "index_name": "Nifty Chemicals",
         "index_type": "SECTOR", "benchmark_priority": "1",
         "effective_from": "2026-01-01", "effective_to": "",
         "verification_status": "VERIFIED_OFFICIAL"},
        {"isin": "INE000A01000", "index_name": "Nifty India Defence",
         "index_type": "THEMATIC", "benchmark_priority": "2",
         "effective_from": "2026-01-01", "effective_to": "",
         "verification_status": "VERIFIED_OFFICIAL"},
    ])
    return master, bhav, indices, mappings


def test_dual_rs_uses_same_aligned_sessions_and_priority():
    master, bhav, indices, mappings = frames()
    row = calculate_dual(master, bhav, indices, mappings).iloc[0]
    assert row["SECONDARY_BENCHMARK_NAME"] == "Nifty Chemicals"
    assert row["SECONDARY_MEMBERSHIP_COUNT"] == 2
    assert row["ALIGNED_SESSIONS"] == 130
    for w in (5, 30, 60, 123):
        assert row[f"RS_VS_NIFTY500_{w}D_PP"] == pytest.approx(5.0)
        assert row[f"RS_VS_SECONDARY_{w}D_PP"] == pytest.approx(8.0)


def test_unknown_or_unverified_membership_is_not_used():
    master, bhav, indices, mappings = frames()
    mappings["verification_status"] = "SNAPSHOT_DATE_UNKNOWN"
    row = calculate_dual(master, bhav, indices, mappings).iloc[0]
    assert row["SECONDARY_BENCHMARK_NAME"] == ""
    assert row["SECONDARY_STATUS"] == "BENCHMARK_UNAVAILABLE"
    assert pd.notna(row["RS_VS_NIFTY500_5D_PP"])
    assert pd.isna(row["RS_VS_SECONDARY_5D_PP"])


def test_future_membership_is_not_used():
    master, bhav, indices, mappings = frames()
    mappings["effective_from"] = "2027-01-01"
    row = calculate_dual(master, bhav, indices, mappings).iloc[0]
    assert row["SECONDARY_BENCHMARK_NAME"] == ""
    assert pd.isna(row["RS_VS_SECONDARY_5D_PP"])


def test_missing_secondary_index_price_history_is_explicit():
    master, bhav, indices, mappings = frames()
    indices = indices[indices["INDEX"] != "Nifty Chemicals"]
    row = calculate_dual(master, bhav, indices, mappings).iloc[0]
    assert row["SECONDARY_STATUS"] == "INDEX_PRICE_HISTORY_UNAVAILABLE"
    assert pd.notna(row["RS_VS_NIFTY500_5D_PP"])
    assert pd.isna(row["RS_VS_SECONDARY_5D_PP"])


def test_missing_stock_price_series_returns_blank_values():
    master, bhav, indices, mappings = frames()
    master.loc[0, "nse_symbol"] = "MISSING"
    row = calculate_dual(master, bhav, indices, mappings).iloc[0]
    assert row["DATA_STATUS"] == "NO_PRICE_SERIES"
    assert pd.isna(row["RS_VS_NIFTY500_5D_PP"])

def test_current_snapshot_membership_is_used_only_on_exact_snapshot_date():
    master, bhav, indices, mappings = frames()
    snapshot_date = pd.Timestamp(indices[indices["INDEX"] == "Nifty 500"]["DATE"].max()).date().isoformat()
    mappings["effective_from"] = snapshot_date
    mappings["verification_status"] = "VERIFIED_OFFICIAL_CURRENT_SNAPSHOT"
    row = calculate_dual(master, bhav, indices, mappings).iloc[0]
    assert row["SECONDARY_BENCHMARK_NAME"] == "Nifty Chemicals"
    assert row["SECONDARY_STATUS"] == "AVAILABLE"
    assert pd.notna(row["RS_VS_SECONDARY_5D_PP"])


def test_current_snapshot_membership_is_not_backdated():
    master, bhav, indices, mappings = frames()
    snapshot_date = pd.Timestamp(indices[indices["INDEX"] == "Nifty 500"]["DATE"].max()).date()
    mappings["effective_from"] = (snapshot_date + pd.Timedelta(days=1)).isoformat()
    mappings["verification_status"] = "VERIFIED_OFFICIAL_CURRENT_SNAPSHOT"
    row = calculate_dual(master, bhav, indices, mappings).iloc[0]
    assert row["SECONDARY_BENCHMARK_NAME"] == ""
    assert row["SECONDARY_STATUS"] == "BENCHMARK_UNAVAILABLE"
    assert pd.isna(row["RS_VS_SECONDARY_5D_PP"])

def test_secondary_index_price_history_alias_is_resolved():
    master, bhav, indices, mappings = frames()
    mappings = mappings[mappings["index_name"] == "Nifty India Defence"].copy()
    mappings["effective_from"] = pd.Timestamp(indices[indices["INDEX"] == "Nifty 500"]["DATE"].max()).date().isoformat()
    mappings["verification_status"] = "VERIFIED_OFFICIAL_CURRENT_SNAPSHOT"
    indices.loc[indices["INDEX"] == "Nifty India Defence", "INDEX"] = "Nifty Ind Defence"
    row = calculate_dual(master, bhav, indices, mappings).iloc[0]
    assert row["SECONDARY_BENCHMARK_NAME"] == "Nifty India Defence"
    assert row["SECONDARY_STATUS"] == "AVAILABLE"
    assert pd.notna(row["RS_VS_SECONDARY_5D_PP"])

def test_normalized_aliases_resolve_public_nse_price_history_names():
    available = ["NIFTY OIL AND GAS", "Nifty Internet", "Nifty CoreHousing",
                 "Nifty New Consump", "Nifty RailwaysPSU"]
    assert resolve_index_history_name("Nifty Oil & Gas", available) == "NIFTY OIL AND GAS"
    assert resolve_index_history_name("Nifty India Internet", available) == "Nifty Internet"
    assert resolve_index_history_name("Nifty Core Housing", available) == "Nifty CoreHousing"
    assert resolve_index_history_name("Nifty India New Age Consumption", available) == "Nifty New Consump"
    assert resolve_index_history_name("Nifty India Railways PSU", available) == "Nifty RailwaysPSU"
