from pathlib import Path

import pandas as pd

from scripts.ingest_eod_folder import ingest_folder


def _sample(exchange):
    if exchange == "NSE":
        return pd.DataFrame({
            "TradDt": ["2026-12-10", "2026-12-10"],
            "FinInstrmId": ["12345", "12345"],
            "TckrSymb": ["AAA", "AAA"],
            "SctySrs": ["EQ", "EQ"],
            "ISIN": ["INE000A01000", "INE000A01000"],
            "OpnPric": [100, 100], "HghPric": [105, 105],
            "LwPric": [99, 99], "ClsPric": [103, 103],
            "TtlTradgVol": [1000, 1000],
        })
    return pd.DataFrame({
        "TradDt": ["2026-12-10"], "FinInstrmId": ["500001"],
        "TckrSymb": ["BBB"], "SctySrs": ["A"],
        "ISIN": ["INE111A01011"], "OpnPric": [200],
        "HghPric": [205], "LwPric": [199], "ClsPric": [203],
        "TtlTradgVol": [2000],
    })


def test_combines_nse_bse_keeps_exchange_separate_and_writes_parquet(tmp_path):
    raw = tmp_path / "raw"
    (raw / "NSE").mkdir(parents=True)
    (raw / "BSE").mkdir(parents=True)
    _sample("NSE").to_csv(raw / "NSE" / "nse.csv", index=False)
    _sample("BSE").to_csv(raw / "BSE" / "bse.csv", index=False)
    output = tmp_path / "processed" / "eod_prices.parquet"

    prices, manifest = ingest_folder(raw, output)

    assert output.exists()
    reread = pd.read_parquet(output)
    assert len(reread) == 3
    assert set(reread.exchange) == {"NSE", "BSE"}
    assert manifest["rows"] == 3
    assert manifest["review_rows"] == 2
    assert manifest["price_adjustment_status"] == "UNKNOWN"
    assert set(prices.loc[prices.exchange.eq("NSE"), "instrument_code"]) == {"12345"}
    assert set(prices.loc[prices.exchange.eq("BSE"), "instrument_code"]) == {"500001"}
    assert (tmp_path / "processed" / "eod_validation_summary.csv").exists()
    assert (tmp_path / "processed" / "eod_manifest.json").exists()


def test_missing_raw_files_fails_with_actionable_message(tmp_path):
    import pytest
    with pytest.raises(FileNotFoundError, match="Add files under"):
        ingest_folder(tmp_path, tmp_path / "out.parquet")
