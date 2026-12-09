#!/usr/bin/env python3
"""Calculate stock RS versus Nifty 500 and one verified secondary NSE index.

For securities with a valid secondary membership, all three price series
(stock, Nifty 500, secondary index) are inner-joined before either RS is
calculated. Thus both RS values use identical dates and window endpoints.
Unknown or unverified membership is never promoted to an active mapping.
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

WINDOWS = (5, 30, 60, 123)
REQUIRED_MASTER = {"isin", "company_name", "nse_symbol", "nse_series", "segment"}
REQUIRED_BHAV = {"DATE", "SYMBOL", "SERIES", "CLOSE"}
REQUIRED_INDICES = {"DATE", "INDEX", "CLOSE"}
REQUIRED_MAPPING = {
    "isin", "index_name", "index_type", "benchmark_priority",
    "effective_from", "effective_to", "verification_status",
}


def load_csv(path: str | Path, required: set[str]) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Required input not found: {path}")
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{path} missing required columns: {sorted(missing)}")
    return frame


def _prices(frame: pd.DataFrame, date_col: str, key_col: str) -> pd.DataFrame:
    out = frame.copy()
    out[date_col] = pd.to_datetime(out[date_col], errors="coerce")
    out[key_col] = out[key_col].astype(str).str.strip()
    out["CLOSE"] = pd.to_numeric(out["CLOSE"], errors="coerce")
    out = out.dropna(subset=[date_col])
    out = out[out["CLOSE"].gt(0)]
    return out


def _active_mappings(mapping: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    m = mapping.copy()
    for col in ("isin", "index_name", "index_type", "verification_status"):
        m[col] = m[col].astype(str).str.strip()
    m["isin"] = m["isin"].str.upper()
    m["effective_from"] = pd.to_datetime(m["effective_from"], errors="coerce")
    m["effective_to"] = pd.to_datetime(m["effective_to"], errors="coerce")
    m["benchmark_priority"] = pd.to_numeric(m["benchmark_priority"], errors="coerce")
    # Only official, explicitly verified membership with a known start date is active.
    official_interval = (
        m["verification_status"].eq("VERIFIED_OFFICIAL")
        & m["effective_from"].notna()
        & m["effective_from"].le(as_of)
        & (m["effective_to"].isna() | m["effective_to"].ge(as_of))
    )
    # A source-dated current constituent snapshot is usable for the current
    # end-of-day dual-RS view only on that exact observation date. It is never
    # used by the weekly/monthly historical crossover scanner.
    current_snapshot = (
        m["verification_status"].eq("VERIFIED_OFFICIAL_CURRENT_SNAPSHOT")
        & m["effective_from"].eq(as_of)
    )
    m = m[
        (official_interval | current_snapshot)
        & m["benchmark_priority"].notna()
        & m["isin"].ne("")
        & m["index_name"].ne("")
    ].copy()
    if m.duplicated(["isin", "index_name"]).any():
        raise ValueError("Duplicate active ISIN/index mappings; resolve mapping file first.")
    return m.sort_values(["isin", "benchmark_priority", "index_type", "index_name"])


def calculate_dual(stock_master: pd.DataFrame, bhav: pd.DataFrame,
                   indices: pd.DataFrame, mappings: pd.DataFrame,
                   broad_benchmark: str = "Nifty 500") -> pd.DataFrame:
    for label, frame, required in (
        ("stock master", stock_master, REQUIRED_MASTER),
        ("bhav history", bhav, REQUIRED_BHAV),
        ("index history", indices, REQUIRED_INDICES),
        ("benchmark mappings", mappings, REQUIRED_MAPPING),
    ):
        missing = required - set(frame.columns)
        if missing:
            raise ValueError(f"{label} missing required columns: {sorted(missing)}")

    master = stock_master.copy()
    for col in ("isin", "nse_symbol", "nse_series"):
        master[col] = master[col].fillna("").astype(str).str.strip()
    master["isin"] = master["isin"].str.upper()
    master["nse_symbol"] = master["nse_symbol"].str.upper()
    master["nse_series"] = master["nse_series"].str.upper()
    master = master[master["nse_symbol"].ne("") & master["nse_series"].ne("")].copy()
    if master["isin"].eq("").any() or master.duplicated(["isin"]).any():
        raise ValueError("Stock master must have one nonblank row per ISIN.")

    prices = _prices(bhav, "DATE", "SYMBOL")
    prices["SYMBOL"] = prices["SYMBOL"].str.upper()
    prices["SERIES"] = prices["SERIES"].astype(str).str.strip().str.upper()
    prices = prices.drop_duplicates(["DATE", "SYMBOL", "SERIES"], keep="last")
    # Index once by security key; avoid rescanning the full 500k-row history
    # for every one of the 3k+ securities.
    price_groups = {
        key: group[["DATE", "CLOSE"]].copy()
        for key, group in prices.groupby(["SYMBOL", "SERIES"], sort=False)
    }

    idx = _prices(indices, "DATE", "INDEX")
    idx["INDEX"] = idx["INDEX"].str.strip()
    idx = idx.drop_duplicates(["DATE", "INDEX"], keep="last")
    index_series = {
        name: group.set_index("DATE")["CLOSE"].sort_index()
        for name, group in idx.groupby("INDEX", sort=False)
    }
    broad = index_series.get(broad_benchmark, pd.Series(dtype=float))
    if broad.empty:
        raise ValueError(f"Broad benchmark {broad_benchmark!r} is missing from index history.")
    as_of = broad.index.max()
    active = _active_mappings(mappings, as_of)

    output = []
    for sec in master.itertuples(index=False):
        hist_frame = price_groups.get((sec.nse_symbol, sec.nse_series))
        hist = (
            hist_frame.set_index("DATE").rename(columns={"CLOSE": "STOCK"}).sort_index()
            if hist_frame is not None
            else pd.DataFrame(columns=["STOCK"], index=pd.DatetimeIndex([], name="DATE"))
        )
        broad_name = broad_benchmark
        row = {
            "AS_OF_DATE": as_of.date().isoformat(),
            "ISIN": sec.isin, "COMPANY_NAME": sec.company_name,
            "SYMBOL": sec.nse_symbol, "SERIES": sec.nse_series,
            "SEGMENT": sec.segment, "STOCK_CLOSE": pd.NA,
            "NIFTY500_CLOSE": pd.NA, "SECONDARY_BENCHMARK_NAME": "",
            "SECONDARY_BENCHMARK_TYPE": "", "SECONDARY_MEMBERSHIP_COUNT": 0,
            "ALIGNED_SESSIONS": 0, "SECONDARY_STATUS": "BENCHMARK_UNAVAILABLE",
        }
        if hist.empty:
            row["DATA_STATUS"] = "NO_PRICE_SERIES"
            for w in WINDOWS:
                row[f"STOCK_RETURN_{w}D_PCT"] = pd.NA
                row[f"NIFTY500_RETURN_{w}D_PCT"] = pd.NA
                row[f"RS_VS_NIFTY500_{w}D_PP"] = pd.NA
                row[f"SECONDARY_RETURN_{w}D_PCT"] = pd.NA
                row[f"RS_VS_SECONDARY_{w}D_PP"] = pd.NA
            output.append(row)
            continue

        candidates = active[active["isin"].eq(sec.isin)]
        row["SECONDARY_MEMBERSHIP_COUNT"] = len(candidates)
        selected = None
        if not candidates.empty:
            selected = candidates.iloc[0]
            row["SECONDARY_BENCHMARK_NAME"] = selected["index_name"]
            row["SECONDARY_BENCHMARK_TYPE"] = selected["index_type"]

        if selected is not None:
            history_name = resolve_index_history_name(selected["index_name"], idx["INDEX"].unique())
            secondary = index_series.get(history_name, pd.Series(dtype=float))
            aligned = hist.join(broad.rename("NIFTY500"), how="inner").join(
                secondary.rename("SECONDARY"), how="inner"
            ).dropna().sort_index()
            if secondary.empty:
                row["SECONDARY_STATUS"] = "INDEX_PRICE_HISTORY_UNAVAILABLE"
                aligned = hist.join(broad.rename("NIFTY500"), how="inner").dropna().sort_index()
            elif aligned.empty:
                row["SECONDARY_STATUS"] = "NO_COMMON_PRICE_SESSIONS"
            else:
                row["SECONDARY_STATUS"] = "AVAILABLE"
        else:
            aligned = hist.join(broad.rename("NIFTY500"), how="inner").dropna().sort_index()

        row["ALIGNED_SESSIONS"] = len(aligned)
        if not aligned.empty:
            last = aligned.iloc[-1]
            row["AS_OF_DATE"] = aligned.index[-1].date().isoformat()
            row["STOCK_CLOSE"] = last["STOCK"]
            row["NIFTY500_CLOSE"] = last["NIFTY500"]
        for window in WINDOWS:
            fields = {
                f"STOCK_RETURN_{window}D_PCT": pd.NA,
                f"NIFTY500_RETURN_{window}D_PCT": pd.NA,
                f"RS_VS_NIFTY500_{window}D_PP": pd.NA,
                f"SECONDARY_RETURN_{window}D_PCT": pd.NA,
                f"RS_VS_SECONDARY_{window}D_PP": pd.NA,
            }
            if len(aligned) > window:
                current, base = aligned.iloc[-1], aligned.iloc[-(window + 1)]
                stock_ret = (current["STOCK"] / base["STOCK"] - 1) * 100
                broad_ret = (current["NIFTY500"] / base["NIFTY500"] - 1) * 100
                fields[f"STOCK_RETURN_{window}D_PCT"] = stock_ret
                fields[f"NIFTY500_RETURN_{window}D_PCT"] = broad_ret
                fields[f"RS_VS_NIFTY500_{window}D_PP"] = stock_ret - broad_ret
                if selected is not None and "SECONDARY" in aligned.columns and row["SECONDARY_STATUS"] == "AVAILABLE":
                    secondary_ret = (current["SECONDARY"] / base["SECONDARY"] - 1) * 100
                    fields[f"SECONDARY_RETURN_{window}D_PCT"] = secondary_ret
                    fields[f"RS_VS_SECONDARY_{window}D_PP"] = stock_ret - secondary_ret
            row.update(fields)
        row["DATA_STATUS"] = (
            "INSUFFICIENT_HISTORY" if len(aligned) <= 5 else "AVAILABLE"
        )
        output.append(row)

    result = pd.DataFrame(output)
    if not result.empty:
        result = result.sort_values("RS_VS_NIFTY500_123D_PP", ascending=False, na_position="last")
        result = result.reset_index(drop=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock-master", default=str(ROOT / "data/reference/unified_stock_master.csv"))
    parser.add_argument("--bhav", default=str(ROOT / "data/phase1_history/bhav_history.csv"))
    parser.add_argument("--indices", default=str(ROOT / "data/phase1_history/index_history.csv"))
    parser.add_argument("--mappings", default=str(ROOT / "data/reference/secondary_benchmark_mapping.csv"))
    parser.add_argument("--benchmark", default="Nifty 500")
    parser.add_argument("--out", default=str(ROOT / "data/stock_dual_rs.csv"))
    args = parser.parse_args()
    master = load_csv(args.stock_master, REQUIRED_MASTER)
    bhav = load_csv(args.bhav, REQUIRED_BHAV)
    indices = load_csv(args.indices, REQUIRED_INDICES)
    mappings = load_csv(args.mappings, REQUIRED_MAPPING)
    result = calculate_dual(master, bhav, indices, mappings, args.benchmark)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(out, index=False)
    for w in WINDOWS:
        print(f"{w}D broad RS available: {result[f'RS_VS_NIFTY500_{w}D_PP'].notna().sum()}")
        print(f"{w}D secondary RS available: {result[f'RS_VS_SECONDARY_{w}D_PP'].notna().sum()}")
    print(f"Rows: {len(result)}; output: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
