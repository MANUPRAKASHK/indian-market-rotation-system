#!/usr/bin/env python3
"""Scan completed weekly/monthly zero-line RS crossovers.

RS is stock period return minus benchmark period return in percentage points.
The newest resampled bucket is excluded because the source may end mid-week
or mid-month. This favours confirmed signals over incomplete candles.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
INDEX_PRICE_ALIASES = {
    "NIFTY INDIA DEFENCE": "NIFTY IND DEFENCE",
    "NIFTY INDIA MANUFACTURING": "NIFTY INDIA MFG",
    "NIFTY INDIA DIGITAL": "NIFTY IND DIGITAL",
    "NIFTY INDIA TOURISM": "NIFTY IND TOURISM",
    "NIFTY CONSUMER DURABLES": "NIFTY CONSR DURBL",
    "NIFTY LARGE MIDCAP 250": "NIFTY LARGEMID250",
    "NIFTY MIDCAP SELECT": "NIFTY MID SELECT",
    "NIFTY SMALLCAP 100": "NIFTY SMLCAP 100",
    "NIFTY SMALLCAP 250": "NIFTY SMLCAP 250",
    "NIFTY SMALLCAP 50": "NIFTY SMLCAP 50",
    "NIFTY TOTAL MARKET": "NIFTY TOTAL MKT",
    "NIFTY CAPITAL MARKETS": "NIFTY CAPITAL MKT",
    "NIFTY FINANCIAL SERVICES": "NIFTY FIN SERVICE",
    "NIFTY FINANCIAL SERVICES EX BANK": "NIFTY FINSEREXBNK",
    "NIFTY FINANCIAL SERVICES 25 50": "NIFTY FINSRV25 50",
    "NIFTY OIL GAS": "NIFTY OIL AND GAS",
    "NIFTY INDIA INFRASTRUCTURE LOGISTICS": "NIFTY INFRALOG",
    "NIFTY INDIA CONSUMPTION": "NIFTY CONSUMPTION",
    "NIFTY CORE HOUSING": "Nifty CoreHousing",
    "NIFTY INDIA INTERNET": "NIFTY INTERNET",
    "NIFTY INDIA NEW AGE CONSUMPTION": "Nifty New Consump",
    "NIFTY INDIA RAILWAYS PSU": "Nifty RailwaysPSU",
    "NIFTY MIDSMALL HEALTHCARE": "NIFTY MIDSML HLTH",
    "NIFTY MIDSMALL INDIA CONSUMPTION": "NIFTY MS IND CONS",
}
def _norm_index(value):
    import re
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())
def resolve_index_history_name(requested, available_names):
    lookup = {_norm_index(name): name for name in available_names}
    wanted = _norm_index(requested)
    if wanted in lookup:
        return lookup[wanted]
    alias = next((v for k, v in INDEX_PRICE_ALIASES.items() if _norm_index(k) == wanted), None)
    if alias and _norm_index(alias) in lookup:
        return lookup[_norm_index(alias)]
    return None

MASTER = {"isin", "company_name", "nse_symbol", "nse_series", "segment"}
BHAV = {"DATE", "SYMBOL", "SERIES", "CLOSE"}
INDICES = {"DATE", "INDEX", "CLOSE"}
MAPPING = {"isin", "index_name", "index_type", "benchmark_priority", "effective_from", "effective_to", "verification_status"}

def clean_prices(frame, date_col, key_col):
    out = frame.copy()
    out[date_col] = pd.to_datetime(out[date_col], errors="coerce")
    out[key_col] = out[key_col].fillna("").astype(str).str.strip()
    out["CLOSE"] = pd.to_numeric(out["CLOSE"], errors="coerce")
    return out.dropna(subset=[date_col]).loc[lambda x: x.CLOSE.gt(0)]

def active_mappings(mapping, as_of):
    m = mapping.copy()
    for c in ("isin", "index_name", "index_type", "verification_status"):
        m[c] = m[c].fillna("").astype(str).str.strip()
    m["isin"] = m["isin"].str.upper()
    m["effective_from"] = pd.to_datetime(m["effective_from"], errors="coerce")
    m["effective_to"] = pd.to_datetime(m["effective_to"], errors="coerce")
    m["benchmark_priority"] = pd.to_numeric(m["benchmark_priority"], errors="coerce")
    m = m[
        m.verification_status.eq("VERIFIED_OFFICIAL")
        & m.effective_from.notna() & m.effective_from.le(as_of)
        & (m.effective_to.isna() | m.effective_to.ge(as_of))
        & m.benchmark_priority.notna() & m["isin"].ne("") & m.index_name.ne("")
    ]
    return m.sort_values(["isin", "benchmark_priority", "index_type", "index_name"])

def completed_rs(aligned, frequency):
    bars = aligned.resample(frequency).last().dropna()
    # Always discard the newest bucket: its completion cannot be proven from
    # daily data alone without an authoritative exchange holiday calendar.
    if len(bars):
        bars = bars.iloc[:-1]
    if len(bars) < 2:
        return pd.Series(dtype=float, name="RS_PP")
    return ((bars.STOCK.pct_change() - bars.BENCHMARK.pct_change()) * 100).dropna()

def scan_row(aligned, frequency, timeframe, benchmark, sec):
    rs = completed_rs(aligned, frequency)
    row = {
        "ISIN": sec.isin, "SYMBOL": sec.nse_symbol, "COMPANY_NAME": sec.company_name,
        "SEGMENT": sec.segment, "TIMEFRAME": timeframe, "BENCHMARK": benchmark,
        "COMPLETED_CANDLES": len(rs), "ALIGNED_SESSIONS": len(aligned), "LATEST_RS_PP": pd.NA,
        "PREVIOUS_RS_PP": pd.NA, "LATEST_CANDLE_END_DATE": "", "PREVIOUS_CANDLE_END_DATE": "",
        "CROSSOVER": "NO_CROSSOVER", "SIGNAL_DATE": "",
    }
    if rs.empty:
        row["CROSSOVER"] = "INSUFFICIENT_COMPLETED_CANDLES"
        return row
    latest = float(rs.iloc[-1])
    row["LATEST_RS_PP"] = latest
    row["LATEST_CANDLE_END_DATE"] = rs.index[-1].date().isoformat()
    if len(rs) > 1:
        previous = float(rs.iloc[-2])
        row["PREVIOUS_RS_PP"] = previous
        row["PREVIOUS_CANDLE_END_DATE"] = rs.index[-2].date().isoformat()
        if previous <= 0 < latest:
            row["CROSSOVER"] = "BULLISH_ZERO_CROSS"
            row["SIGNAL_DATE"] = rs.index[-1].date().isoformat()
        elif previous >= 0 > latest:
            row["CROSSOVER"] = "BEARISH_ZERO_CROSS"
            row["SIGNAL_DATE"] = rs.index[-1].date().isoformat()
    return row

def calculate_scans(stock_master, bhav, indices, mappings, broad_benchmark="Nifty 500"):
    for label, frame, required in (("stock master", stock_master, MASTER), ("bhav", bhav, BHAV), ("indices", indices, INDICES), ("mappings", mappings, MAPPING)):
        missing = required - set(frame.columns)
        if missing:
            raise ValueError(f"{label} missing columns: {sorted(missing)}")
    master = stock_master.copy()
    for c in ("isin", "company_name", "nse_symbol", "nse_series", "segment"):
        master[c] = master[c].fillna("").astype(str).str.strip()
    master["isin"] = master["isin"].str.upper()
    master["nse_symbol"] = master.nse_symbol.str.upper()
    master["nse_series"] = master.nse_series.str.upper()
    master = master[master.nse_symbol.ne("") & master.nse_series.ne("")]
    if master["isin"].eq("").any() or master["isin"].duplicated().any():
        raise ValueError("Stock master must contain one nonblank ISIN row per security.")
    prices = clean_prices(bhav, "DATE", "SYMBOL")
    prices["SYMBOL"] = prices.SYMBOL.str.upper()
    prices["SERIES"] = prices.SERIES.fillna("").astype(str).str.strip().str.upper()
    prices = prices.drop_duplicates(["DATE", "SYMBOL", "SERIES"], keep="last")
    price_groups = {
        key: group[["DATE", "CLOSE"]].copy()
        for key, group in prices.groupby(["SYMBOL", "SERIES"], sort=False)
    }
    idx = clean_prices(indices, "DATE", "INDEX")
    idx["INDEX"] = idx.INDEX.str.strip()
    idx = idx.drop_duplicates(["DATE", "INDEX"], keep="last")
    index_series = {
        name: group.set_index("DATE").CLOSE.sort_index()
        for name, group in idx.groupby("INDEX", sort=False)
    }
    broad = index_series.get(broad_benchmark, pd.Series(dtype=float))
    if broad.empty:
        raise ValueError(f"Broad benchmark {broad_benchmark!r} is missing.")
    active = active_mappings(mappings, broad.index.max())
    output = []
    for sec in master.itertuples(index=False):
        hist_frame = price_groups.get((sec.nse_symbol, sec.nse_series))
        hist = (
            hist_frame.set_index("DATE").rename(columns={"CLOSE": "STOCK"}).sort_index()
            if hist_frame is not None
            else pd.DataFrame(columns=["STOCK"], index=pd.DatetimeIndex([], name="DATE"))
        )
        broad_aligned = hist.join(broad.rename("BENCHMARK"), how="inner").dropna().sort_index()
        candidates = active[active["isin"].eq(sec.isin)]
        if not candidates.empty:
            selected = candidates.iloc[0]
            history_name = resolve_index_history_name(selected.index_name, idx["INDEX"].unique())
            secondary = index_series.get(history_name, pd.Series(dtype=float))
            if not secondary.empty:
                triple = hist.join(broad.rename("BROAD"), how="inner").join(secondary.rename("SECONDARY"), how="inner").dropna().sort_index()
                if not triple.empty:
                    # Both RS scans use the exact same triple-aligned sessions.
                    broad_aligned = triple[["STOCK", "BROAD"]].rename(columns={"BROAD": "BENCHMARK"})
                    secondary_aligned = triple[["STOCK", "SECONDARY"]].rename(columns={"SECONDARY": "BENCHMARK"})
                    for freq, label in (("W-FRI", "WEEKLY"), ("ME", "MONTHLY")):
                        output.append(scan_row(secondary_aligned, freq, label, selected.index_name, sec))
        for freq, label in (("W-FRI", "WEEKLY"), ("ME", "MONTHLY")):
            output.append(scan_row(broad_aligned, freq, label, broad_benchmark, sec))
    result = pd.DataFrame(output)
    if not result.empty:
        result = result.sort_values(["TIMEFRAME", "CROSSOVER", "LATEST_RS_PP"], ascending=[True, True, False], na_position="last").reset_index(drop=True)
    return result

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stock-master", default=str(ROOT / "data/reference/unified_stock_master.csv"))
    ap.add_argument("--bhav", default=str(ROOT / "data/phase1_history/bhav_history.csv"))
    ap.add_argument("--indices", default=str(ROOT / "data/phase1_history/index_history.csv"))
    ap.add_argument("--mappings", default=str(ROOT / "data/reference/secondary_benchmark_mapping.csv"))
    ap.add_argument("--benchmark", default="Nifty 500")
    ap.add_argument("--out", default=str(ROOT / "data/rs_zero_crossovers.csv"))
    args = ap.parse_args()
    frames = []
    for path, required in ((args.stock_master, MASTER), (args.bhav, BHAV), (args.indices, INDICES), (args.mappings, MAPPING)):
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
        missing = required - set(frame.columns)
        if missing:
            raise ValueError(f"{path} missing columns: {sorted(missing)}")
        frames.append(frame)
    result = calculate_scans(*frames, args.benchmark)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(out, index=False)
    print(f"Rows: {len(result)}; bullish: {(result.CROSSOVER == 'BULLISH_ZERO_CROSS').sum()}; bearish: {(result.CROSSOVER == 'BEARISH_ZERO_CROSS').sum()}")
    print(f"Output: {out}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
