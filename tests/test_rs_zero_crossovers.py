import pandas as pd
from scripts.rs_zero_crossovers import calculate_scans

def fixture():
    dates = pd.bdate_range("2026-01-01", periods=45)
    stock = [100.0]
    bench = [100.0]
    for i in range(1, len(dates)):
        stock.append(stock[-1] * (1.012 if i < 8 else 0.998))
        bench.append(bench[-1] * 1.002)
    bhav = pd.DataFrame({"DATE": dates, "SYMBOL": "ABC", "SERIES": "EQ", "CLOSE": stock})
    indices = pd.DataFrame({
        "DATE": list(dates) + list(dates),
        "INDEX": ["Nifty 500"] * len(dates) + ["Nifty Chemicals"] * len(dates),
        "CLOSE": bench + bench,
    })
    master = pd.DataFrame([{"isin": "INE000A01001", "company_name": "ABC Ltd", "nse_symbol": "ABC", "nse_series": "EQ", "segment": "MAIN_BOARD"}])
    mappings = pd.DataFrame(columns=["isin", "index_name", "index_type", "benchmark_priority", "effective_from", "effective_to", "verification_status"])
    return master, bhav, indices, mappings

def test_emits_weekly_and_monthly_rows():
    result = calculate_scans(*fixture())
    assert set(result.TIMEFRAME) == {"WEEKLY", "MONTHLY"}
    assert set(result.BENCHMARK) == {"Nifty 500"}
    assert len(result) == 2

def test_latest_partial_week_and_month_are_excluded():
    result = calculate_scans(*fixture())
    weekly = result[result.TIMEFRAME == "WEEKLY"].iloc[0]
    monthly = result[result.TIMEFRAME == "MONTHLY"].iloc[0]
    assert pd.Timestamp(weekly.LATEST_CANDLE_END_DATE) < pd.Timestamp('2026-03-04')
    assert pd.Timestamp(monthly.LATEST_CANDLE_END_DATE) < pd.Timestamp('2026-03-04')
    assert monthly.COMPLETED_CANDLES == 1

def test_secondary_rows_require_verified_dated_membership():
    master, bhav, indices, mappings = fixture()
    mappings = pd.DataFrame([{"isin": "INE000A01001", "index_name": "Nifty Chemicals", "index_type": "SECTOR", "benchmark_priority": "1", "effective_from": "2026-01-01", "effective_to": "", "verification_status": "VERIFIED_OFFICIAL"}])
    result = calculate_scans(master, bhav, indices, mappings)
    assert set(result.BENCHMARK) == {"Nifty 500", "Nifty Chemicals"}
    assert len(result) == 4

def test_broad_and_secondary_scans_use_same_triple_aligned_sessions():
    master, bhav, indices, mappings = fixture()
    mappings = pd.DataFrame([{"isin": "INE000A01001", "index_name": "Nifty Chemicals", "index_type": "SECTOR", "benchmark_priority": "1", "effective_from": "2026-01-01", "effective_to": "", "verification_status": "VERIFIED_OFFICIAL"}])
    missing_date = pd.Timestamp("2026-01-12")
    indices = indices[~((indices.INDEX == "Nifty Chemicals") & (pd.to_datetime(indices.DATE) == missing_date))]
    result = calculate_scans(master, bhav, indices, mappings)
    broad = result[(result.TIMEFRAME == "WEEKLY") & (result.BENCHMARK == "Nifty 500")].iloc[0]
    secondary = result[(result.TIMEFRAME == "WEEKLY") & (result.BENCHMARK == "Nifty Chemicals")].iloc[0]
    assert broad.ALIGNED_SESSIONS == secondary.ALIGNED_SESSIONS
    assert broad.LATEST_CANDLE_END_DATE == secondary.LATEST_CANDLE_END_DATE
