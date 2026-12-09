import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from datetime import date
import pandas as pd
import pytest

from scripts.phase2_history_backfill import aggregate_weekly, parse_bhav_ohlcv


def test_weekly_aggregation_uses_first_open_last_close_extremes_and_volume():
    daily = pd.DataFrame([
        ["2026-12-07","ABC","EQ",9,10,12,9,11,100,1,10,50,50],
        ["2026-12-08","ABC","EQ",11,11,13,10,12,200,2,20,100,50],
        ["2026-12-09","ABC","EQ",12,12,14,11,13,300,3,30,150,50],
        ["2026-12-10","ABC","EQ",13,13,15,12,14,400,4,40,200,50],
        ["2026-12-11","ABC","EQ",14,14,16,13,15,500,5,50,250,50],
    ], columns=["DATE","SYMBOL","SERIES","PREV_CLOSE","OPEN","HIGH","LOW","CLOSE","VOLUME","TURNOVER_LACS","TRADES","DELIV_QTY","DELIV_PCT"])
    weekly = aggregate_weekly(daily)
    assert len(weekly) == 1
    row = weekly.iloc[0]
    assert row.OPEN == 10 and row.HIGH == 16 and row.LOW == 9 and row.CLOSE == 15
    assert row.VOLUME == 1500 and row.SESSION_COUNT == 5


def test_weekly_aggregation_excludes_incomplete_latest_week():
    daily = pd.DataFrame([
        ["2026-12-07","ABC","EQ",9,10,12,9,11,100,1,10,50,50],
        ["2026-12-08","ABC","EQ",11,11,13,10,12,200,2,20,100,50],
        ["2026-12-14","ABC","EQ",12,12,14,11,13,300,3,30,150,50],
    ], columns=["DATE","SYMBOL","SERIES","PREV_CLOSE","OPEN","HIGH","LOW","CLOSE","VOLUME","TURNOVER_LACS","TRADES","DELIV_QTY","DELIV_PCT"])
    weekly = aggregate_weekly(daily)
    assert set(weekly.WEEK_END) == {"2026-12-11"}


def test_weekly_requires_ohlcv_columns():
    with pytest.raises(ValueError):
        aggregate_weekly(pd.DataFrame({"DATE": ["2026-01-01"]}))
