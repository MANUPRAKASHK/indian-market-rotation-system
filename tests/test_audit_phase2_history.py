import pandas as pd
import pytest

from scripts.audit_phase2_history import audit_history


def test_reports_archive_session_gaps_and_blank_isins():
    daily = pd.DataFrame([
        ["2024-01-01", "AAA", "EQ", "INE000000001", 10, 11, 9, 10, 100],
        ["2024-01-02", "AAA", "EQ", "INE000000001", 10, 12, 9, 11, 120],
        ["2024-01-03", "AAA", "EQ", "", 11, 12, 10, 11, 90],
        ["2024-01-01", "BBB", "EQ", "INE000000002", 20, 21, 19, 20, 200],
        ["2024-01-03", "BBB", "EQ", "INE000000002", 20, 22, 19, 21, 220],
    ], columns=["DATE","SYMBOL","SERIES","ISIN","OPEN","HIGH","LOW","CLOSE","VOLUME"])
    weekly = pd.DataFrame([
        ["2024-01-05", "AAA", "EQ", "INE000000001", 10, 12, 9, 11, 310],
        ["2024-01-05", "BBB", "EQ", "INE000000002", 20, 22, 19, 21, 420],
    ], columns=["WEEK_END","SYMBOL","SERIES","ISIN","OPEN","HIGH","LOW","CLOSE","VOLUME"])

    security, by_isin, transitions, summary = audit_history(daily, weekly)
    aaa = security[security.SYMBOL.eq("AAA")].iloc[0]
    bbb = security[security.SYMBOL.eq("BBB")].iloc[0]
    assert aaa["ARCHIVE_SESSIONS_IN_SPAN"] == 3
    assert aaa["ABSENT_ARCHIVE_SESSIONS"] == 0
    assert aaa["BLANK_ISIN_ROWS"] == 1
    assert aaa["IDENTITY_STATUS"] == "MIXED_IDENTIFIED_AND_BLANK_REVIEW"
    assert bbb["ABSENT_ARCHIVE_SESSIONS"] == 1
    assert summary["blank_isin_rows"] == 1
    assert len(by_isin) == 2
    assert transitions.empty


def test_flags_duplicate_keys_and_invalid_ohlc():
    daily = pd.DataFrame([
        ["2024-01-01", "AAA", "EQ", "INE000000001", 10, 8, 9, 10, 100],
        ["2024-01-01", "AAA", "EQ", "INE000000001", 10, 11, 9, 10, 100],
    ], columns=["DATE","SYMBOL","SERIES","ISIN","OPEN","HIGH","LOW","CLOSE","VOLUME"])
    weekly = pd.DataFrame([
        ["2024-01-05", "AAA", "EQ", "INE000000001", 10, 11, 9, 10, 200],
    ], columns=["WEEK_END","SYMBOL","SERIES","ISIN","OPEN","HIGH","LOW","CLOSE","VOLUME"])
    security, _, _, summary = audit_history(daily, weekly)
    assert summary["duplicate_daily_key_rows"] == 2
    assert summary["invalid_ohlcv_rows"] == 1
    assert security.iloc[0]["DUPLICATE_KEY_ROWS"] == 2


def test_requires_date_and_identity_fields():
    with pytest.raises(ValueError, match="Daily data missing"):
        audit_history(pd.DataFrame({"SYMBOL": ["AAA"]}), pd.DataFrame())


def test_multiple_isins_create_observation_review_not_inferred_effective_dates():
    daily = pd.DataFrame([
        ["2024-01-01", "CCC", "EQ", "INE000000003", 10, 11, 9, 10, 100],
        ["2024-01-03", "CCC", "EQ", "INE000000004", 10, 12, 9, 11, 120],
    ], columns=["DATE","SYMBOL","SERIES","ISIN","OPEN","HIGH","LOW","CLOSE","VOLUME"])
    weekly = pd.DataFrame([
        ["2024-01-05", "CCC", "EQ", "INE000000004", 10, 12, 9, 11, 220],
    ], columns=["WEEK_END","SYMBOL","SERIES","ISIN","OPEN","HIGH","LOW","CLOSE","VOLUME"])
    security, _, transitions, _ = audit_history(daily, weekly)
    assert security.iloc[0]["IDENTITY_STATUS"] == "MULTIPLE_ISINS_REVIEW"
    assert len(transitions) == 2
    assert set(transitions["REVIEW_STATUS"]) == {"OBSERVED_ISIN_CHANGE_REQUIRES_OFFICIAL_EFFECTIVE_DATE"}
    assert "EFFECTIVE_DATE" not in transitions.columns
