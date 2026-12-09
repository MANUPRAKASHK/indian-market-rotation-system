#!/usr/bin/env python3
"""Build current-snapshot-only mappings; never infer historical membership."""
import argparse
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser();p.add_argument("--snapshots",type=Path,default=ROOT/"data/reference/index_constituent_snapshots.csv");p.add_argument("--as-of-date",required=True);p.add_argument("--out",type=Path,default=ROOT/"data/reference/secondary_benchmark_mapping.csv");a=p.parse_args()
 s=pd.read_csv(a.snapshots,dtype=str,keep_default_na=False)
 s=s[(s.as_of_date==a.as_of_date)&(s.membership_status=="AS_OF_DATE_RECORDED")&(s.source_type=="NSE_INDICES_OFFICIAL_CURRENT_SNAPSHOT")].copy()
 if s.empty:
  out=pd.DataFrame(columns=["isin","index_name","index_type","benchmark_priority","effective_from","effective_to","verification_status"])
 else:
  out=s[["isin","index_name","index_type"]].drop_duplicates()
  out["benchmark_priority"]=out.index_type.map({"SECTOR":1,"INDUSTRY":2,"THEMATIC":3}).fillna(9).astype(int)
  out["effective_from"]=a.as_of_date;out["effective_to"]=""
  out["verification_status"]="VERIFIED_OFFICIAL_CURRENT_SNAPSHOT"
  out=out[["isin","index_name","index_type","benchmark_priority","effective_from","effective_to","verification_status"]]
 a.out.parent.mkdir(parents=True,exist_ok=True);out.to_csv(a.out,index=False)
 print(f"Current snapshot mappings: {len(out)} for {a.as_of_date}; no historical intervals created")
if __name__=="__main__":main()
