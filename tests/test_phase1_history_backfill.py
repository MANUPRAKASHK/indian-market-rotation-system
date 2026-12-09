from datetime import date

import pandas as pd
import pytest

from scripts import phase1_history_backfill as backfill


def test_parse_bhav_keeps_main_board_and_sme_series(monkeypatch):
    source = pd.DataFrame({
        "DATE": ["2026-12-01"] * 6,
        "SYMBOL": ["A", "B", "C", "D", "E", "F"],
        "SERIES": ["EQ", "BE", "BZ", "SM", "ST", "SZ"],
        "CLOSE": [10, 11, 12, 13, 14, 15],
    })
    monkeypatch.setattr(backfill.ub, "parse", lambda raw: source.copy())
    result = backfill.parse_bhav(b"mock", date(2026, 12, 1))
    assert set(result["SERIES"]) == {"EQ", "BE", "BZ", "SM", "ST", "SZ"}
    assert len(result) == 6


def test_parse_bhav_rejects_wrong_date(monkeypatch):
    source = pd.DataFrame({
        "DATE": ["2026-11-30"], "SYMBOL": ["A"], "SERIES": ["EQ"], "CLOSE": [10]
    })
    monkeypatch.setattr(backfill.ub, "parse", lambda raw: source.copy())
    with pytest.raises(ValueError, match="date mismatch"):
        backfill.parse_bhav(b"mock", date(2026, 12, 1))


def test_run_backfill_writes_only_to_phase1_output_and_is_resumable(tmp_path, monkeypatch):
    day = date(2026, 12, 1)
    prices = pd.DataFrame({
        "DATE": [day.isoformat()] * 2,
        "SYMBOL": ["A", "B"], "SERIES": ["EQ", "SM"], "CLOSE": [100, 50],
    })
    indices = pd.DataFrame({
        "DATE": [day.isoformat(), day.isoformat()],
        "INDEX": ["Nifty 500", "Nifty IT"], "CLOSE": [20000, 35000],
    })
    monkeypatch.setattr(backfill, "parse_bhav", lambda raw, expected: prices.copy())
    monkeypatch.setattr(backfill, "parse_indices", lambda raw, expected: indices.copy())
    calls = {"bhav": 0, "index": 0}

    def get_bhav(_day):
        calls["bhav"] += 1
        return b"bhav"

    def get_index(_day):
        calls["index"] += 1
        return b"index"

    result = backfill.run_backfill(
        day, day, tmp_path / "phase1_history",
        bhav_downloader=get_bhav, index_downloader=get_index,
    )
    assert result["total_bhav_sessions"] == 1
    assert result["series"] == {"EQ": 1, "SM": 1}
    assert (tmp_path / "phase1_history" / "bhav_history.csv").exists()
    assert (tmp_path / "phase1_history" / "index_history.csv").exists()
    coverage_path = tmp_path / "phase1_history" / "index_coverage.csv"
    assert coverage_path.exists()
    coverage = pd.read_csv(coverage_path)
    assert set(coverage["INDEX"]) == {"Nifty 500", "Nifty IT"}
    assert set(coverage["sessions"]) == {1}
    assert result["total_distinct_indices"] == 2
    assert not (tmp_path / "bhav_master.csv").exists()
    assert calls == {"bhav": 1, "index": 1}

    backfill.run_backfill(
        day, day, tmp_path / "phase1_history",
        bhav_downloader=get_bhav, index_downloader=get_index,
    )
    assert calls == {"bhav": 1, "index": 1}
