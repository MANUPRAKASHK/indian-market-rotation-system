from datetime import date
from pathlib import Path

import pandas as pd

from scripts.backfill_eod_parquet import load_holidays
from scripts.build_verified_reference_data import build_calendar


ROOT = Path(__file__).resolve().parents[1]


def test_official_2026_calendar_identifies_january_15_holiday_and_muhurat_session():
    frame, lookup = load_holidays(ROOT / "data/reference/exchange_holidays.csv",
                                  date(2026, 1, 1), date(2026, 12, 10))
    assert lookup[("NSE", date(2026, 1, 15))].SESSION_STATUS == "HOLIDAY"
    assert lookup[("BSE", date(2026, 1, 15))].SESSION_STATUS == "HOLIDAY"
    assert lookup[("NSE", date(2026, 11, 8))].SESSION_STATUS == "SPECIAL_OPEN"
    assert lookup[("BSE", date(2026, 11, 8))].SESSION_STATUS == "SPECIAL_OPEN"
    assert not frame["SESSION_DATE"].eq(date(2026, 12, 25)).any()


def test_calendar_keeps_verified_holidays_and_unresolved_special_sessions_explicit():
    manifest = {
        "sources": [
            {"exchange": "NSE", "trade_date_file": "20260114", "valid_rows": 10,
             "source_file": "nse.csv", "sha256": "abc"},
            {"exchange": "BSE", "trade_date_file": "20260114", "valid_rows": 10,
             "source_file": "bse.csv", "sha256": "def"},
        ],
        "official_calendar": [
            {"EXCHANGE": "NSE", "SESSION_DATE": "2026-01-15", "SESSION_STATUS": "HOLIDAY",
             "SOURCE": "official NSE notice", "VERIFICATION_STATUS": "VERIFIED"},
            {"EXCHANGE": "BSE", "SESSION_DATE": "2026-01-15", "SESSION_STATUS": "HOLIDAY",
             "SOURCE": "official BSE notice", "VERIFICATION_STATUS": "VERIFIED"},
            {"EXCHANGE": "NSE", "SESSION_DATE": "2026-11-08", "SESSION_STATUS": "SPECIAL_OPEN",
             "SOURCE": "NSE Muhurat notice", "VERIFICATION_STATUS": "VERIFIED"},
        ],
        "missing_exchange_dates": [
            {"exchange": "NSE", "date": "2026-11-08", "status": "NOT_PUBLISHED_OR_UNAVAILABLE"}
        ],
    }
    calendar = build_calendar(manifest)
    nse_holiday = calendar[(calendar["EXCHANGE"] == "NSE") &
                           (calendar["SESSION_DATE"] == "2026-01-15")].iloc[0]
    nse_muhurat = calendar[(calendar["EXCHANGE"] == "NSE") &
                           (calendar["SESSION_DATE"] == "2026-11-08")].iloc[0]
    assert nse_holiday["SESSION_STATUS"] == "HOLIDAY"
    assert nse_holiday["VERIFICATION_STATUS"] == "VERIFIED"
    assert nse_muhurat["SESSION_STATUS"] == "UNKNOWN"
    assert nse_muhurat["VERIFICATION_STATUS"] == "PENDING_VERIFICATION"
