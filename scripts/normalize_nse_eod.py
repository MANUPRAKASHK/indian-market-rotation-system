"""Normalize manually downloaded NSE CM UDiFF Common Bhavcopy ZIP/CSV files.
No network access or exchange scraping is performed.
"""
from __future__ import annotations
import argparse, hashlib, zipfile
from pathlib import Path
import pandas as pd

ALIASES = {
 "trade_date":["TradDt","TRADE_DATE","DATE1","Date"], "instrument_code":["FinInstrmId","FININSTRMID","INSTRUMENT_CODE"], "symbol":["TckrSymb","SYMBOL","Symbol"],
 "series":["SctySrs","SERIES","Series"], "isin":["ISIN","ISINCode","ISIN_CODE"],
 "open":["OpnPric","OPEN_PRICE","Open Price","OPEN"], "high":["HghPric","HIGH_PRICE","High Price","HIGH"],
 "low":["LwPric","LOW_PRICE","Low Price","LOW"], "close":["ClsPric","CLOSE_PRICE","Close Price","CLOSE"],
 "prev_close":["PrvsClsgPric","PREV_CLOSE","Prev Close"],
 "volume":["TtlTradgVol","TTL_TRDQNTY","TOTTRDQTY","Total Traded Quantity"],
 "turnover":["TtlTrfVal","TURNOVER_LACS","TOTTRDVAL","Turnover"],
 "trades":["TtlNbOfTxsExctd","NO_OF_TRADES","TOTALTRADES","No. of Trades"],
 "vwap":["VWAP","AvgPric","AVG_PRICE","Average Price"]}
REQUIRED=["trade_date","symbol","series","open","high","low","close","volume"]

def read_source(path: Path):
 if path.suffix.lower()==".zip":
  with zipfile.ZipFile(path) as z:
   names=[n for n in z.namelist() if n.lower().endswith(".csv")]
   if not names: raise ValueError("ZIP contains no CSV file.")
   preferred=[n for n in names if "bhavcopy_nse_cm" in n.lower()]
   member=max(preferred or names,key=lambda n:z.getinfo(n).file_size)
   with z.open(member) as f: return pd.read_csv(f),member
 return pd.read_csv(path),path.name

def normalize_frame(raw: pd.DataFrame, source_file="NOT AVAILABLE", source_sha256="NOT AVAILABLE", exchange="NSE"):
 exchange=str(exchange).strip().upper()
 if exchange not in {"NSE","BSE"}: raise ValueError("exchange must be NSE or BSE")
 lookup={str(c).strip().lower():c for c in raw.columns}; selected={}
 for target,aliases in ALIASES.items():
  for alias in aliases:
   if alias.lower() in lookup: selected[target]=lookup[alias.lower()]; break
 missing=[x for x in REQUIRED if x not in selected]
 if missing: raise ValueError("Unrecognised NSE UDiFF layout. Missing required fields: "+", ".join(missing)+". Source headers: "+", ".join(map(str,raw.columns)))
 out=pd.DataFrame(index=raw.index)
 for target,source in selected.items(): out[target]=raw[source]
 # Parse ISO dates explicitly before applying NSE's day-first convention to other formats.
 date_text=out["trade_date"].astype("string").str.strip()
 iso_mask=date_text.str.match(r"^\d{4}-\d{2}-\d{2}",na=False)
 parsed_dates=pd.Series(pd.NaT,index=out.index,dtype="datetime64[ns]")
 if iso_mask.any():
  parsed_dates.loc[iso_mask]=pd.to_datetime(date_text.loc[iso_mask],errors="coerce",format="ISO8601")
 if (~iso_mask).any():
  parsed_dates.loc[~iso_mask]=pd.to_datetime(date_text.loc[~iso_mask],errors="coerce",dayfirst=True,format="mixed")
 out["trade_date"]=parsed_dates.dt.date
 for c in ["symbol","series"]: out[c]=out[c].astype("string").str.strip().str.upper()
 if "instrument_code" in out: out["instrument_code"]=out["instrument_code"].astype("string").str.strip()
 if "isin" in out: out["isin"]=out["isin"].astype("string").str.strip().str.upper()
 out["exchange"]=exchange
 out["price_adjustment_status"]="UNKNOWN"
 for c in ["open","high","low","close","prev_close","volume","turnover","trades","vwap"]:
  if c in out: out[c]=pd.to_numeric(out[c].astype("string").str.replace(",","",regex=False),errors="coerce")
 out["source_file"]=source_file; out["source_sha256"]=source_sha256
 out["source_status"]="AVAILABLE"; out["validation_status"]="VALID"
 bad_date=out.trade_date.isna()
 bad_id=out.symbol.isna()|out.symbol.eq("")|out.series.isna()|out.series.eq("")
 missing_ohlc=out[["open","high","low","close"]].isna().any(axis=1)
 invalid_ohlc=(out.high<out[["open","low","close"]].max(axis=1))|(out.low>out[["open","high","close"]].min(axis=1))|(out[["open","high","low","close"]]<=0).any(axis=1)
 bad_vol=out.volume.isna()|(out.volume<0)
 out.loc[bad_date|bad_id|missing_ohlc|invalid_ohlc|bad_vol,"validation_status"]="REVIEW"
 if "isin" in out:
  out["data_status"]="AVAILABLE"
  out.loc[out["isin"].isna()|out["isin"].astype("string").str.strip().eq(""),"data_status"]="PENDING VERIFICATION"
 else: out["data_status"]="NOT AVAILABLE"
 if "instrument_code" in out and out["instrument_code"].notna().any():
  duplicate_key=out["instrument_code"].where(out["instrument_code"].notna() & out["instrument_code"].ne(""), out["symbol"]+"|"+out["series"])
  dup=pd.DataFrame({"trade_date":out["trade_date"],"identity":duplicate_key}).duplicated(["trade_date","identity"],keep=False)
  out.loc[dup,"validation_status"]="REVIEW"
  out=out.assign(_duplicate_identity=duplicate_key).drop_duplicates(["trade_date","_duplicate_identity"],keep="last").drop(columns="_duplicate_identity")
 else:
  dup=out.duplicated(["trade_date","symbol","series"],keep=False)
  out.loc[dup,"validation_status"]="REVIEW"
  out=out.drop_duplicates(["trade_date","symbol","series"],keep="last")
 return out.sort_values(["trade_date","symbol","series"],na_position="last").reset_index(drop=True)

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument("source",type=Path,help="Downloaded NSE UDiFF CSV or ZIP")
 p.add_argument("--out",type=Path,default=Path("data/processed/nse_cm_eod.parquet"))
 p.add_argument("--exchange",choices=["NSE","BSE"],default="NSE",help="Exchange represented by the source file")
 a=p.parse_args()
 if not a.source.exists(): p.error(f"Source file not found: {a.source}")
 digest=hashlib.sha256(a.source.read_bytes()).hexdigest()
 raw,member=read_source(a.source); out=normalize_frame(raw,member,digest,a.exchange)
 a.out.parent.mkdir(parents=True,exist_ok=True); out.to_parquet(a.out,index=False)
 print(f"Source SHA-256: {digest}\nInput rows: {len(raw)}\nOutput rows: {len(out)}")
 print(f"Valid rows: {(out.validation_status=='VALID').sum()}\nReview rows: {(out.validation_status=='REVIEW').sum()}\nOutput: {a.out}")
if __name__=="__main__": main()
