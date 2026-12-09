import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from datetime import date
import pandas as pd
import pytest
import io, zipfile

from scripts.phase2_history_backfill import aggregate_weekly, parse_bhav_ohlcv, parse_index_ohlc


def test_weekly_aggregation_uses_first_open_last_close_extremes_and_volume():
    daily = pd.DataFrame([
        ["2026-12-07","ABC","EQ",9,10,12,9,11,100,1,10,50,50],
        ["2026-12-08","ABC","EQ",11,11,13,10,12,200,2,20,100,50],
        ["2026-12-09","ABC","EQ",12,12,14,11,13,300,3,30,150,50],
        ["2026-12-10","ABC","EQ",13,13,15,12,14,400,4,40,200,50],
        ["2026-12-11","ABC","EQ",14,14,16,13,15,500,5,50,250,50],
    ], columns=["DATE","SYMBOL","SERIES","PREV_CLOSE","OPEN","HIGH","LOW","CLOSE","VOLUME","TURNOVER_LACS","TRADES","DELIV_QTY","DELIV_PCT"])
    daily["ISIN"] = ""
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
    daily["ISIN"] = ""
    weekly = aggregate_weekly(daily)
    assert set(weekly.WEEK_END) == {"2026-12-11"}


def test_weekly_requires_ohlcv_columns():
    with pytest.raises(ValueError):
        aggregate_weekly(pd.DataFrame({"DATE": ["2026-01-01"]}))

def test_udiff_parser_preserves_isin_and_ohlcv():
    raw = pd.DataFrame([{
        "TradDt":"2024-01-02T00:00:00", "TckrSymb":"ABC", "SctySrs":"EQ",
        "ISIN":"INE000A01000", "Sgmt":"CM", "PrvsClsgPric":99,
        "OpnPric":100, "HghPric":105, "LwPric":98, "ClsPric":104,
        "TtlTradgVol":1000, "TtlTrfVal":102000, "TtlNbOfTxsExctd":50,
    }]).to_csv(index=False).encode()
    zipped=io.BytesIO()
    with zipfile.ZipFile(zipped,"w") as z:
        z.writestr("sample.csv",raw)
    out=parse_bhav_ohlcv(zipped.getvalue(),date(2024,1,2))
    assert out.iloc[0].ISIN == "INE000A01000"
    assert out.iloc[0].OPEN == 100 and out.iloc[0].CLOSE == 104
    assert out.iloc[0].VOLUME == 1000 and out.iloc[0].TURNOVER_LACS == pytest.approx(1.02)


def test_index_parser_keeps_unclassified_market_indices():
    raw=pd.DataFrame([{
        "MKT":"Y","SECURITY":"Nifty 500","PREV_CL_PR":99,"OPEN_PRICE":100,
        "HIGH_PRICE":102,"LOW_PRICE":98,"CLOSE_PRICE":101,"HI_52_WK":120,"LO_52_WK":80,
    },{
        "MKT":"Y","SECURITY":"Nifty Unclassified Test","PREV_CL_PR":49,"OPEN_PRICE":50,
        "HIGH_PRICE":52,"LOW_PRICE":48,"CLOSE_PRICE":51,"HI_52_WK":60,"LO_52_WK":40,
    }]).to_csv(index=False).encode()
    zipped=io.BytesIO()
    with zipfile.ZipFile(zipped,"w") as z:
        z.writestr("pd020124.csv",raw)
    out=parse_index_ohlc(zipped.getvalue(),date(2024,1,2))
    assert "Nifty Unclassified Test" in set(out.INDEX)
