#!/usr/bin/env python3
"""Build the two agreed Phase 4 discovery views from verified Stage 3/4 outputs.

View 1: all stocks in sectors outperforming Nifty 500 at both 1M and 3M.
View 2: independent completed weekly and monthly RS zero-line crossovers
across the full verified NSE/BSE Main Board universe.
"""
import argparse
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REF = DATA / "reference"
NA = "NOT AVAILABLE"
SECTOR_OUT = DATA / "phase4_sector_led_stocks.csv"
CROSS_OUT = DATA / "phase4_rs_zero_crossovers.csv"


def _read(path):
    return pd.read_csv(path) if path and Path(path).exists() else pd.DataFrame()


def _verified_sector_index_map(mapping, as_of):
    required = {"GROUP_TYPE", "GROUP_ID", "BENCHMARK_INDEX", "EFFECTIVE_FROM",
                "EFFECTIVE_TO", "SOURCE", "VERIFICATION_STATUS"}
    if mapping.empty or required - set(mapping.columns):
        return {}
    m = mapping.copy()
    m["EFFECTIVE_FROM"] = pd.to_datetime(m["EFFECTIVE_FROM"], errors="coerce")
    m["EFFECTIVE_TO"] = pd.to_datetime(m["EFFECTIVE_TO"], errors="coerce")
    m["VERIFICATION_STATUS"] = m["VERIFICATION_STATUS"].astype(str).str.upper().str.strip()
    m = m[(m["GROUP_TYPE"].astype(str).str.upper() == "SECTOR") &
          (m["VERIFICATION_STATUS"] == "VERIFIED") & m["SOURCE"].notna() &
          m["EFFECTIVE_FROM"].notna() & (m["EFFECTIVE_FROM"] <= as_of) &
          (m["EFFECTIVE_TO"].isna() | (m["EFFECTIVE_TO"] >= as_of))]
    if m["GROUP_ID"].duplicated().any():
        raise ValueError("More than one active verified benchmark mapping exists for a sector")
    return dict(zip(m["GROUP_ID"].astype(str), m["BENCHMARK_INDEX"].astype(str)))


def build_sector_led_view(daily, sector_history, benchmark_mapping, security_master=None):
    columns = ["AS_OF_DATE", "SECTOR_INDEX", "SECTOR_RS_1M_PP", "SECTOR_RS_3M_PP",
               "SECTOR_ID", "SECURITY_ID", "LISTING_ID", "COMPANY_NAME", "SYMBOL", "EXCHANGE",
               "LISTING_SEGMENT", "RS_1W_PP", "RS_2W_PP", "RS_3W_PP", "RS_1M_PP",
               "RS_3M_PP", "RS_ACCEL_1W_PP", "RS_ACCEL_2W_PP", "RS_ACCEL_3W_PP",
               "RS_ACCEL_1M_PP", "RS_ACCEL_3M_PP", "ACCELERATION_STATUS",
               "STOCK_RANK_IN_SECTOR"]
    if daily.empty or sector_history.empty:
        return pd.DataFrame(columns=columns)
    d = daily.copy()
    d["AS_OF_DATE"] = pd.to_datetime(d["AS_OF_DATE"], errors="coerce")
    d = d.dropna(subset=["AS_OF_DATE"])
    d = d[(d["LISTING_SEGMENT"].astype(str).str.upper() == "MAIN_BOARD") &
          d["EXCHANGE"].astype(str).str.upper().isin(["NSE", "BSE"])]
    latest_date = d["AS_OF_DATE"].max()
    d = d.sort_values(["LISTING_ID", "AS_OF_DATE"])
    current = d[d["AS_OF_DATE"].eq(latest_date)].copy()
    exchange_by_security = current.groupby("SECURITY_ID")["EXCHANGE"].apply(
        lambda values: " / ".join(sorted(set(values.astype(str)), key=lambda x: (x != "NSE", x)))
    ).to_dict()
    # A verified SECURITY_ID identifies the company across listings. Keep one
    # representative listing for ranking while retaining all exchange labels.
    current["_EXCHANGE_ORDER"] = current["EXCHANGE"].map({"NSE": 0, "BSE": 1}).fillna(9)
    current = current.sort_values(["_EXCHANGE_ORDER", "LISTING_ID"]).drop_duplicates(
        "SECURITY_ID", keep="first"
    ).drop(columns=["_EXCHANGE_ORDER"])
    s = sector_history.copy()
    s["AS_OF_DATE"] = pd.to_datetime(s["AS_OF_DATE"], errors="coerce")
    s = s[s["AS_OF_DATE"].eq(latest_date) & s["CATEGORY"].astype(str).str.lower().eq("sector")]
    s["RS_1M_PP"] = pd.to_numeric(s["RS_1M_PP"], errors="coerce")
    s["RS_3M_PP"] = pd.to_numeric(s["RS_3M_PP"], errors="coerce")
    leaders = s[s["RS_1M_PP"].gt(0) & s["RS_3M_PP"].gt(0)].copy()
    index_map = _verified_sector_index_map(benchmark_mapping, latest_date)
    if leaders.empty or not index_map:
        return pd.DataFrame(columns=columns)
    sector_to_index = {k: v for k, v in index_map.items()}
    leaders = leaders[leaders["INDEX"].isin(sector_to_index.values())]
    if leaders.empty:
        return pd.DataFrame(columns=columns)
    index_to_sector = {v: k for k, v in sector_to_index.items()}
    leaders["SECTOR_ID"] = leaders["INDEX"].map(index_to_sector)
    current["SECTOR_ID"] = current.get("SECTOR_ID", pd.Series(NA, index=current.index)).astype(str)
    active_ids = set(leaders["SECTOR_ID"].astype(str))
    current = current[current["SECTOR_ID"].isin(active_ids)]
    if current.empty:
        return pd.DataFrame(columns=columns)
    rs_cols = {5: "RS_1W_PP", 10: "RS_2W_PP", 15: "RS_3W_PP",
               21: "RS_1M_PP", 63: "RS_3M_PP"}
    accel_cols = {5: "RS_ACCEL_1W_PP", 10: "RS_ACCEL_2W_PP",
                  15: "RS_ACCEL_3W_PP", 21: "RS_ACCEL_1M_PP",
                  63: "RS_ACCEL_3M_PP"}
    company_lookup = {}
    if security_master is not None and not security_master.empty:
        required_master = {"SECURITY_ID", "LISTING_ID", "COMPANY_NAME", "EFFECTIVE_FROM",
                           "EFFECTIVE_TO", "VERIFICATION_STATUS", "SOURCE"}
        if required_master - set(security_master.columns):
            raise ValueError("security master lacks effective-dated company-name fields")
        master = security_master.copy()
        master["EFFECTIVE_FROM"] = pd.to_datetime(master["EFFECTIVE_FROM"], errors="coerce")
        master["EFFECTIVE_TO"] = pd.to_datetime(master["EFFECTIVE_TO"], errors="coerce")
        master["VERIFICATION_STATUS"] = master["VERIFICATION_STATUS"].astype(str).str.upper().str.strip()
        master = master[(master["VERIFICATION_STATUS"] == "VERIFIED") &
                        master["SOURCE"].notna() & master["EFFECTIVE_FROM"].notna() &
                        (master["EFFECTIVE_FROM"] <= latest_date) &
                        (master["EFFECTIVE_TO"].isna() | (master["EFFECTIVE_TO"] >= latest_date))]
        if master.duplicated(["SECURITY_ID", "LISTING_ID"]).any():
            raise ValueError("Multiple active verified company-name records for one listing")
        company_lookup = master.set_index("LISTING_ID")["COMPANY_NAME"].to_dict()
    lookup = {}
    for listing, group in d.groupby("LISTING_ID", sort=False):
        group = group.sort_values("AS_OF_DATE").reset_index(drop=True)
        lookup[str(listing)] = group
    output = []
    for row in current.itertuples(index=False):
        group = lookup.get(str(row.LISTING_ID))
        if group is None:
            continue
        latest = group.iloc[-1]
        record = {"AS_OF_DATE": latest["AS_OF_DATE"].date().isoformat(),
                  "SECTOR_ID": str(row.SECTOR_ID), "SECURITY_ID": row.SECURITY_ID,
                  "LISTING_ID": row.LISTING_ID,
                  "COMPANY_NAME": company_lookup.get(row.LISTING_ID, row.SYMBOL),
                  "SYMBOL": row.SYMBOL,
                  "EXCHANGE": exchange_by_security.get(row.SECURITY_ID, row.EXCHANGE),
                  "LISTING_SEGMENT": row.LISTING_SEGMENT}
        complete_accel = True
        for horizon, name in rs_cols.items():
            rs_col = f"RS_{horizon}S_PP"
            value = pd.to_numeric(pd.Series([latest.get(rs_col)]), errors="coerce").iloc[0]
            record[name] = value
            prior = group.iloc[-1-horizon] if len(group) > horizon else None
            prior_value = pd.to_numeric(pd.Series([prior.get(rs_col)]), errors="coerce").iloc[0] if prior is not None else pd.NA
            acceleration = value - prior_value if pd.notna(value) and pd.notna(prior_value) else pd.NA
            record[accel_cols[horizon]] = acceleration
            complete_accel = complete_accel and pd.notna(acceleration)
        record["ACCELERATION_STATUS"] = "AVAILABLE" if complete_accel else "PARTIAL HISTORY"
        output.append(record)
    out = pd.DataFrame(output)
    leader_lookup = leaders.set_index("SECTOR_ID")[["INDEX", "RS_1M_PP", "RS_3M_PP"]].to_dict("index")
    out["SECTOR_INDEX"] = out["SECTOR_ID"].map(lambda x: leader_lookup[x]["INDEX"])
    out["SECTOR_RS_1M_PP"] = out["SECTOR_ID"].map(lambda x: leader_lookup[x]["RS_1M_PP"])
    out["SECTOR_RS_3M_PP"] = out["SECTOR_ID"].map(lambda x: leader_lookup[x]["RS_3M_PP"])
    out = out.sort_values(["SECTOR_INDEX", "RS_3M_PP", "RS_1M_PP", "RS_1W_PP"],
                          ascending=[True, False, False, False]).reset_index(drop=True)
    out["STOCK_RANK_IN_SECTOR"] = out.groupby("SECTOR_ID").cumcount() + 1
    return out.reindex(columns=columns)


def build_zero_crossover_view(weekly, monthly, daily, security_master=None):
    columns = ["FREQUENCY", "CROSSOVER_DATE", "PERIOD_START", "PERIOD_END",
               "SECURITY_ID", "LISTING_ID", "COMPANY_NAME", "SYMBOL", "EXCHANGE", "LISTING_SEGMENT",
               "SECTOR_ID", "PREVIOUS_PERIOD_RS_PP", "RS_CLOSE_PP", "CURRENT_ABOVE_ZERO",
               "CROSSOVER_DIRECTION", "PERIOD_STATUS"]
    latest_sector = {}
    if not daily.empty and {"LISTING_ID", "SECTOR_ID", "AS_OF_DATE"}.issubset(daily.columns):
        d = daily.sort_values("AS_OF_DATE").drop_duplicates("LISTING_ID", keep="last")
        latest_sector = d.set_index("LISTING_ID")["SECTOR_ID"].to_dict()
    company_lookup = {}
    if security_master is not None and not security_master.empty and not daily.empty:
        master = security_master.copy()
        master["EFFECTIVE_FROM"] = pd.to_datetime(master["EFFECTIVE_FROM"], errors="coerce")
        master["EFFECTIVE_TO"] = pd.to_datetime(master["EFFECTIVE_TO"], errors="coerce")
        master["VERIFICATION_STATUS"] = master["VERIFICATION_STATUS"].astype(str).str.upper().str.strip()
        as_of = pd.to_datetime(daily["AS_OF_DATE"], errors="coerce").max()
        master = master[(master["VERIFICATION_STATUS"] == "VERIFIED") &
                        master["EFFECTIVE_FROM"].le(as_of) &
                        (master["EFFECTIVE_TO"].isna() | master["EFFECTIVE_TO"].ge(as_of))]
        if master.duplicated(["SECURITY_ID", "LISTING_ID"]).any():
            raise ValueError("Multiple active verified company-name records for one listing")
        company_lookup = master.set_index("LISTING_ID")["COMPANY_NAME"].to_dict()
    rows = []
    for frequency, frame in (("WEEKLY", weekly), ("MONTHLY", monthly)):
        if frame.empty:
            continue
        f = frame.copy()
        f = f[(f["LISTING_SEGMENT"].astype(str).str.upper() == "MAIN_BOARD") &
              f["EXCHANGE"].astype(str).str.upper().isin(["NSE", "BSE"])]
        latest = f.sort_values("AS_OF_DATE").drop_duplicates("LISTING_ID", keep="last")
        current_state = latest.groupby("SECURITY_ID")["RS_SIDE"].apply(
            lambda values: "ABOVE ZERO" if values.eq("ABOVE ZERO").any() else "NO"
        ).to_dict()
        events = f[f["CROSSOVER_DIRECTION"].eq("CROSSED ABOVE ZERO")]
        for r in events.itertuples(index=False):
            rows.append({"FREQUENCY": frequency, "CROSSOVER_DATE": r.AS_OF_DATE,
                         "PERIOD_START": r.PERIOD_START, "PERIOD_END": r.PERIOD_END,
                         "SECURITY_ID": r.SECURITY_ID, "LISTING_ID": r.LISTING_ID,
                         "COMPANY_NAME": company_lookup.get(r.LISTING_ID, r.SYMBOL),
                         "SYMBOL": r.SYMBOL, "EXCHANGE": r.EXCHANGE,
                         "LISTING_SEGMENT": r.LISTING_SEGMENT,
                         "SECTOR_ID": latest_sector.get(r.LISTING_ID, NA),
                         "PREVIOUS_PERIOD_RS_PP": r.PREVIOUS_PERIOD_RS_PP,
                         "RS_CLOSE_PP": r.RS_CLOSE_PP,
                         "CURRENT_ABOVE_ZERO": "YES" if current_state.get(r.SECURITY_ID) == "ABOVE ZERO" else "NO",
                         "CROSSOVER_DIRECTION": r.CROSSOVER_DIRECTION,
                         "PERIOD_STATUS": r.PERIOD_STATUS})
    out = pd.DataFrame(rows, columns=columns)
    if not out.empty:
        # Suppress duplicate NSE/BSE listings for a verified common security ID.
        out["EXCHANGE_LISTINGS"] = out.groupby(
            ["FREQUENCY", "SECURITY_ID"]
        )["EXCHANGE"].transform(lambda values: " / ".join(sorted(set(values), key=lambda x: (x != "NSE", x))))
        out["_EXCHANGE_ORDER"] = out["EXCHANGE"].map({"NSE": 0, "BSE": 1}).fillna(9)
        out = out.sort_values(["CROSSOVER_DATE", "_EXCHANGE_ORDER", "RS_CLOSE_PP"],
                              ascending=[False, True, False])
        out = out.drop_duplicates(["FREQUENCY", "SECURITY_ID"], keep="first")
        out["EXCHANGE"] = out["EXCHANGE_LISTINGS"]
        out = out.drop(columns=["_EXCHANGE_ORDER", "EXCHANGE_LISTINGS"]).sort_values(
            ["CROSSOVER_DATE", "FREQUENCY", "RS_CLOSE_PP"], ascending=[False, True, False]
        ).reset_index(drop=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--daily", default=str(DATA / "stock_rs_daily_history.csv"))
    ap.add_argument("--weekly", default=str(DATA / "stock_rs_weekly_history.csv"))
    ap.add_argument("--monthly", default=str(DATA / "stock_rs_monthly_history.csv"))
    ap.add_argument("--sectors", default=str(DATA / "sector_index_rotation_history.csv"))
    ap.add_argument("--benchmark-mapping", default=str(REF / "group_benchmark_mapping.csv"))
    ap.add_argument("--security-master", default=str(REF / "security_master.csv"))
    ap.add_argument("--sector-out", default=str(SECTOR_OUT))
    ap.add_argument("--cross-out", default=str(CROSS_OUT))
    args = ap.parse_args()
    daily, weekly, monthly = _read(args.daily), _read(args.weekly), _read(args.monthly)
    sector_history, mapping = _read(args.sectors), _read(args.benchmark_mapping)
    security_master = _read(args.security_master)
    sector = build_sector_led_view(daily, sector_history, mapping, security_master)
    cross = build_zero_crossover_view(weekly, monthly, daily, security_master)
    Path(args.sector_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.cross_out).parent.mkdir(parents=True, exist_ok=True)
    sector.to_csv(args.sector_out, index=False)
    cross.to_csv(args.cross_out, index=False)
    print(f"Phase 4 sector-led rows: {len(sector)}; independent weekly/monthly zero-line events: {len(cross)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
