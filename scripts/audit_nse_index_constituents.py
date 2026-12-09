#!/usr/bin/env python3
"""Discover free NSE Indices constituent CSVs across the sectoral/thematic catalogue.

A successful download is stored as an observed current snapshot. The observed date
is NOT backdated into historical effective membership. Failed/unpublished URLs are
recorded in an audit CSV so the catalogue remains complete without fabricated data.
"""
from __future__ import annotations
import argparse, csv, io, re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import requests

ROOT=Path(__file__).resolve().parents[1]
BASE="https://www.niftyindices.com/IndexConstituent/ind_nifty{}_list.csv"
ALIASES={
 "Nifty Chemicals":"Chemicals", "Nifty India Defence":"indiaDefence",
 "Nifty India Manufacturing":"indiaManufacturing", "Nifty India Infrastructure & Logistics":"indiaInfrastructureLogistics",
 "Nifty EV & New Age Automotive":"evNewAgeAutomotive", "Nifty Capital Markets":"capitalMarkets",
 "Nifty Financial Services":"FinService", "Nifty Financial Services 25/50":"FinService2550",
 "Nifty Financial Services Ex-Bank":"FinServiceExBank", "Nifty Oil & Gas":"OilAndGas",
}
def candidates(name):
    if name in ALIASES: return [ALIASES[name]]
    n=re.sub(r"^Nifty\s+","",name,flags=re.I)
    n=re.sub(r"\s+Index$","",n,flags=re.I)
    words=re.findall(r"[A-Za-z0-9]+",n)
    if not words: return []
    camel=words[0].lower()+''.join(w.title() for w in words[1:])
    pascal=''.join(w.title() for w in words)
    return list(dict.fromkeys([pascal,camel]))
def parse_csv(content):
    frame=pd.read_csv(io.BytesIO(content),dtype=str,keep_default_na=False)
    aliases={re.sub(r"[^A-Z0-9]","",c.upper()):c for c in frame.columns}
    def col(*names):
        for n in names:
            k=re.sub(r"[^A-Z0-9]","",n.upper())
            if k in aliases:return aliases[k]
        return None
    isin=col("ISIN","ISIN Code","ISIN NUMBER")
    symbol=col("Symbol","Trading Symbol")
    company=col("Company Name","Name of Company","Issuer Name")
    industry=col("Industry")
    series=col("Series")
    if not isin or not symbol: raise ValueError("CSV lacks ISIN/Symbol columns")
    rows=[]
    for _,r in frame.iterrows():
        code=str(r[isin]).strip().upper()
        if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]",code): continue
        rows.append({"company_name":str(r[company]).strip() if company else "",
          "industry":str(r[industry]).strip() if industry else "",
          "symbol":str(r[symbol]).strip().upper(),
          "series":str(r[series]).strip().upper() if series else "", "isin":code})
    if not rows: raise ValueError("No valid ISIN constituent rows parsed")
    return rows
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--universe",type=Path,default=ROOT/"data/reference/index_universe.csv")
    ap.add_argument("--snapshots",type=Path,default=ROOT/"data/reference/index_constituent_snapshots.csv")
    ap.add_argument("--audit",type=Path,default=ROOT/"data/reference/index_constituent_source_audit.csv")
    ap.add_argument("--as-of-date",required=True)
    args=ap.parse_args()
    universe=pd.read_csv(args.universe,dtype=str,keep_default_na=False)
    universe=universe[universe.family.str.lower().isin(["sectoral","thematic"])]
    headers={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept":"text/csv,text/plain,*/*","Referer":"https://www.niftyindices.com/"}
    observed=datetime.now(timezone.utc).isoformat(timespec="seconds")
    def audit_one(item):
        typ="SECTOR" if item.family.lower()=="sectoral" else "THEMATIC"
        record={"index_id":item.index_id,"index_name":item.index_name,"index_type":typ,"family":item.family,
          "source_status":"NOT_FOUND","source_url":"","http_status":"","constituent_count":0,"as_of_date":args.as_of_date,"detail":""}
        rows_out=[]
        session=requests.Session()
        session.headers.update(headers)
        for slug in candidates(item.index_name):
            url=BASE.format(slug)
            try:
                response=session.get(url,timeout=(5,10))
                record["source_url"]=url;record["http_status"]=str(response.status_code)
                if response.status_code!=200 or not response.content.strip(): continue
                rows=parse_csv(response.content)
                record["source_status"]="AVAILABLE";record["constituent_count"]=len(rows);record["detail"]="Official NSE Indices CSV parsed"
                for r in rows:
                    rows_out.append({"snapshot_id":f"{item.index_id}_{args.as_of_date}","index_name":item.index_name,"index_type":typ,
                      "company_name":r["company_name"],"industry":r["industry"],"symbol":r["symbol"],"series":r["series"],
                      "isin":r["isin"],"observed_at":observed,"as_of_date":args.as_of_date,"effective_from":"","effective_to":"",
                      "membership_status":"AS_OF_DATE_RECORDED","source_type":"NSE_INDICES_OFFICIAL_CURRENT_SNAPSHOT","source_reference":url})
                break
            except Exception as e:
                record["detail"]=str(e)[:250]
        if record["source_status"]=="NOT_FOUND" and not record["detail"]:
            record["detail"]="No matching public constituent CSV found using official static-file naming patterns"
        return record,rows_out
    snapshots=[]
    audit=[]
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures=[pool.submit(audit_one,item) for item in universe.itertuples(index=False)]
        for future in as_completed(futures):
            record,rows_out=future.result()
            audit.append(record);snapshots.extend(rows_out)
            print(f"{record['source_status']} | {record['index_name']} | {record['constituent_count']}",flush=True)
    audit.sort(key=lambda x:x["index_id"])
    snapshots.sort(key=lambda x:(x["index_name"],x["isin"]))
    args.snapshots.parent.mkdir(parents=True,exist_ok=True)
    fields=["snapshot_id","index_name","index_type","company_name","industry","symbol","series","isin","observed_at","as_of_date","effective_from","effective_to","membership_status","source_type","source_reference"]
    existing=[]
    if args.snapshots.exists(): existing=list(csv.DictReader(args.snapshots.open(encoding="utf-8-sig",newline="")))
    keys={(x.get("snapshot_id"),x.get("index_name"),x.get("isin")) for x in existing}
    add=[x for x in snapshots if (x["snapshot_id"],x["index_name"],x["isin"]) not in keys]
    with args.snapshots.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(existing);w.writerows(add)
    pd.DataFrame(audit).to_csv(args.audit,index=False)
    print(f"Index sources available: {sum(x['source_status']=='AVAILABLE' for x in audit)}/{len(audit)}; new constituent rows: {len(add)}")
if __name__=="__main__":main()
