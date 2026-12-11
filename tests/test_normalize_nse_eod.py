import pandas as pd
import pytest
from scripts.normalize_nse_eod import normalize_frame

def sample():
 return pd.DataFrame({"TradDt":["2026-12-03","2026-12-03"],"TckrSymb":["RELIANCE","TCS"],"SctySrs":["EQ","EQ"],"ISIN":["INE002A01018","INE467B01029"],"OpnPric":[1500,3000],"HghPric":[1520,3020],"LwPric":[1490,2990],"ClsPric":[1510,3010],"PrvsClsgPric":[1505,2995],"TtlTradgVol":[100000,200000],"TtlTrfVal":[151000000,602000000],"TtlNbOfTxsExctd":[1000,2000]})

def test_udiff_headers_and_values():
 r=normalize_frame(sample(),"sample.csv","abc")
 assert list(r.symbol)==["RELIANCE","TCS"]
 assert r.loc[0,"trade_date"]==pd.Timestamp("2026-12-03").date()
 assert r.loc[0,"close"]==1510 and r.loc[0,"volume"]==100000
 assert r.loc[0,"validation_status"]=="VALID" and r.loc[0,"source_sha256"]=="abc"

def test_day_first_nse_date_format():
 x=sample(); x["TradDt"]="03/12/2026"
 r=normalize_frame(x)
 assert set(r.trade_date)=={pd.Timestamp("2026-12-03").date()}

def test_invalid_ohlc_flagged_not_repaired():
 x=sample(); x.loc[0,"HghPric"]=1400
 r=normalize_frame(x)
 assert r.loc[r.symbol=="RELIANCE","validation_status"].iloc[0]=="REVIEW"

def test_duplicate_instrument_date_flagged_then_deduplicated():
 x=sample(); x.loc[1,"TckrSymb"]="RELIANCE"
 r=normalize_frame(x)
 assert len(r)==2 and set(r.validation_status)=={"REVIEW"}

def test_missing_optional_isin_explicit():
 r=normalize_frame(sample().drop(columns=["ISIN"]))
 assert set(r.data_status)=={"NOT AVAILABLE"}

def test_unknown_layout_fails_loudly():
 with pytest.raises(ValueError,match="Missing required fields"):
  normalize_frame(pd.DataFrame({"unknown":[1]}))

def test_preserves_exchange_instrument_token_isin_and_unadjusted_raw_basis():
 x=sample()
 x["FinInstrmId"]=["500325","1234"]
 r=normalize_frame(x)
 assert r.loc[0,"instrument_code"]=="500325"
 assert r.loc[0,"isin"]=="INE002A01018"
 assert set(r["exchange"])=={"NSE"}
 assert set(r["price_adjustment_status"])=={"UNADJUSTED"}


def test_bse_udiff_source_uses_same_normalized_contract_without_identity_guessing():
 x=pd.DataFrame({"TradDt":["2026-12-10"],"FinInstrmId":["500325"],"ISIN":["INE002A01018"],
                 "TckrSymb":["RELIANCE"],"SctySrs":["A"],"OpnPric":[1500],"HghPric":[1520],
                 "LwPric":[1490],"ClsPric":[1510],"TtlTradgVol":[100000]})
 r=normalize_frame(x,"bse.csv","bsehash",exchange="BSE")
 assert r.loc[0,"exchange"]=="BSE"
 assert r.loc[0,"instrument_code"]=="500325"
 assert r.loc[0,"isin"]=="INE002A01018"
 assert r.loc[0,"price_adjustment_status"]=="UNADJUSTED"

def test_legacy_nse_bhavcopy_headers_map_traded_quantity_to_volume():
 x=pd.DataFrame({"SYMBOL":["ABC"],"SERIES":["EQ"],"DATE1":["10-Dec-2026"],
                 "OPEN_PRICE":[100],"HIGH_PRICE":[105],"LOW_PRICE":[99],"CLOSE_PRICE":[104],
                 "PREV_CLOSE":[101],"TTL_TRD_QNTY":[123456],"TURNOVER_LACS":[128.5],
                 "NO_OF_TRADES":[250]})
 r=normalize_frame(x,"legacy.csv","legacyhash")
 assert r.loc[0,"volume"]==123456
 assert r.loc[0,"close"]==104
 assert r.loc[0,"validation_status"]=="VALID"
