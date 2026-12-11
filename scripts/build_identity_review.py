#!/usr/bin/env python3
"""Build normalized, review-only identity/listing/alias ledgers from validated artifacts.

The ledgers are not a production security master: no IDs are fabricated and no
record is marked VERIFIED. ISIN is retained as an external identity key.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

def _read(path: str) -> pd.DataFrame:
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    if frame.empty:
        raise ValueError(f"Input report is empty: {path}")
    return frame

def _json_list(value: str, isin: str) -> list[dict]:
    try:
        items = json.loads(value or "[]")
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid identity JSON for {isin}") from exc
    if not isinstance(items, list) or any(not isinstance(x, dict) for x in items):
        raise ValueError(f"Identity JSON must be a list of objects for {isin}")
    return items

def build_ledgers(bse_validation: pd.DataFrame, nse_lookback: pd.DataFrame):
    required = {"ISIN", "BSE_SCRIP_CODE", "BSE_SYMBOL", "BSE_COMPANY_NAME",
                "BSE_SOURCE_DATE", "NSE_SOURCE_DATE", "NSE_MATCH_COUNT",
                "NSE_IDENTITY_CANDIDATES_JSON", "BHAVCOPY_DATE",
                "BHAVCOPY_CODE_MATCH", "DUPLICATE_ISIN_GROUP_STATUS"}
    missing = required - set(bse_validation.columns)
    if missing:
        raise ValueError(f"BSE validation missing columns: {sorted(missing)}")
    look_required = {"ISIN", "NSE_CODES_OBSERVED", "NSE_CODE_OBSERVED_DATES_JSON",
                     "NSE_IDENTITY_LOOKBACK_STATUS"}
    missing = look_required - set(nse_lookback.columns)
    if missing:
        raise ValueError(f"NSE lookback missing columns: {sorted(missing)}")

    bse = bse_validation.copy()
    bse["ISIN"] = bse["ISIN"].str.strip().str.upper()
    look = nse_lookback.drop_duplicates("ISIN").set_index("ISIN").to_dict("index")

    security_rows, listing_rows, alias_rows = [], [], []
    for isin, group in bse.groupby("ISIN", sort=True):
        if not isin:
            continue
        nse_count = max(pd.to_numeric(group["NSE_MATCH_COUNT"], errors="coerce").fillna(0))
        bse_codes = sorted(set(group["BSE_SCRIP_CODE"].str.strip()) - {""})
        bse_matches = sorted(set(group.loc[group["BHAVCOPY_CODE_MATCH"].str.lower().isin(["true", "1"]), "BSE_SCRIP_CODE"]))
        bse_group_statuses = sorted(set(group["DUPLICATE_ISIN_GROUP_STATUS"].replace("", pd.NA).dropna()))
        if len(bse_codes) > 1:
            bse_status = ("ONE_CODE_OBSERVED_CURRENT_SESSION" if len(bse_matches) == 1
                          else "MULTIPLE_CODES_OBSERVED_CURRENT_SESSION" if len(bse_matches) > 1
                          else "DUPLICATE_CODE_UNRESOLVED")
        else:
            bse_status = "SINGLE_CODE_OBSERVED_CURRENT_SESSION" if len(bse_matches) == 1 else "SINGLE_CODE_NOT_OBSERVED_CURRENT_SESSION"
        l = look.get(isin, {})
        nse_status = l.get("NSE_IDENTITY_LOOKBACK_STATUS", "")
        security_rows.append({
            "ISIN": isin, "SECURITY_ID": "", "SECURITY_ID_STATUS": "CANDIDATE_ONLY",
            "BSE_CANDIDATE_CODE_COUNT": len(bse_codes), "NSE_IDENTITY_COUNT": int(nse_count),
            "BSE_IDENTITY_EVIDENCE": bse_status,
            "NSE_IDENTITY_EVIDENCE": nse_status or ("ONE_NSE_REFERENCE_IDENTITY" if nse_count == 1 else "NOT_REVIEWED_IN_LOOKBACK"),
            "BSE_SOURCE_DATE": "|".join(sorted(set(group["BSE_SOURCE_DATE"]) - {""})),
            "NSE_SOURCE_DATE": "|".join(sorted(set(group["NSE_SOURCE_DATE"]) - {""})),
            "VERIFICATION_STATUS": "PENDING_VERIFICATION",
        })
        listing_rows.append({
            "EXCHANGE": "BSE", "ISIN": isin, "LISTING_ID": "", "LISTING_SEGMENT": "MAIN_BOARD_CANDIDATE",
            "CANDIDATE_IDENTIFIER_COUNT": len(bse_codes), "OBSERVED_IDENTIFIER_COUNT": len(bse_matches),
            "IDENTIFIER_EVIDENCE_STATUS": bse_status,
            "LISTING_DATE": "|".join(sorted(set(group["BSE_LISTING_DATE"]) - {""})) if "BSE_LISTING_DATE" in group else "",
            "REMOVAL_DATE": "|".join(sorted(set(group["BSE_REMOVAL_DATE"]) - {""})) if "BSE_REMOVAL_DATE" in group else "",
            "VERIFICATION_STATUS": "PENDING_VERIFICATION",
        })
        for _, row in group.iterrows():
            code = row["BSE_SCRIP_CODE"].strip()
            if code:
                alias_rows.append({
                    "EXCHANGE": "BSE", "ISIN": isin, "IDENTIFIER_TYPE": "BSE_SCRIP_CODE",
                    "IDENTIFIER_VALUE": code, "SYMBOL": row["BSE_SYMBOL"],
                    "SERIES": row["BSE_SERIES"], "SOURCE_DATE": row["BSE_SOURCE_DATE"],
                    "OBSERVED_DATE": row["BHAVCOPY_DATE"] if str(row["BHAVCOPY_CODE_MATCH"]).lower() in ("true", "1") else "",
                    "ALIAS_STATUS": "OBSERVED_IN_CURRENT_BHAVCOPY" if str(row["BHAVCOPY_CODE_MATCH"]).lower() in ("true", "1") else "REFERENCE_ONLY",
                    "SOURCE_FIELD": "BSE_SCRIP_CODE", "VERIFICATION_STATUS": "PENDING_VERIFICATION",
                })
        identities = _json_list(group.iloc[0]["NSE_IDENTITY_CANDIDATES_JSON"], isin)
        observed = set(filter(None, str(l.get("NSE_CODES_OBSERVED", "")).split("|")))
        dates_by_code = json.loads(l.get("NSE_CODE_OBSERVED_DATES_JSON", "{}") or "{}")
        unique = {}
        for item in identities:
            code = str(item.get("CODE", "")).strip()
            if not code:
                continue
            key = (code, str(item.get("SYMBOL", "")), str(item.get("SERIES", "")), str(item.get("NAME", "")))
            unique[key] = item
        for (code, symbol, series, name), item in sorted(unique.items()):
            obs_dates = dates_by_code.get(code, [])
            alias_rows.append({
                "EXCHANGE": "NSE", "ISIN": isin, "IDENTIFIER_TYPE": "NSE_INSTRUMENT_TOKEN",
                "IDENTIFIER_VALUE": code, "SYMBOL": symbol, "SERIES": series,
                "SOURCE_DATE": group.iloc[0]["NSE_SOURCE_DATE"],
                "OBSERVED_DATE": "|".join(obs_dates),
                "ALIAS_STATUS": "OBSERVED_IN_LOOKBACK" if code in observed else "REFERENCE_ONLY_OR_NOT_CHECKED",
                "SOURCE_FIELD": "NSE_MII_CODE", "SECURITY_NAME": name,
                "NORMAL_MARKET_ELIGIBILITY": str(item.get("NORMAL_MARKET_ELIGIBILITY", "")),
                "TRADING_STATUS": str(item.get("STATUS", "")),
                "PERMITTED_TO_TRADE": str(item.get("TRADABLE", "")),
                "VERIFICATION_STATUS": "PENDING_VERIFICATION",
            })

    security = pd.DataFrame(security_rows).drop_duplicates("ISIN")
    listing = pd.DataFrame(listing_rows).drop_duplicates(["EXCHANGE", "ISIN"])
    aliases = pd.DataFrame(alias_rows).drop_duplicates(
        ["EXCHANGE", "ISIN", "IDENTIFIER_TYPE", "IDENTIFIER_VALUE", "SYMBOL", "SERIES"]
    )
    summary = {
        "security_candidates": int(len(security)),
        "bse_listing_candidates": int(listing["EXCHANGE"].eq("BSE").sum()),
        "identifier_alias_rows": int(len(aliases)),
        "bse_alias_rows": int(aliases["EXCHANGE"].eq("BSE").sum()),
        "nse_alias_rows": int(aliases["EXCHANGE"].eq("NSE").sum()),
        "bse_duplicate_isin_groups": int((security["BSE_CANDIDATE_CODE_COUNT"] > 1).sum()),
        "nse_lookback_status_counts": security["NSE_IDENTITY_EVIDENCE"].value_counts().to_dict(),
        "status": "REVIEW_ONLY_NOT_PRODUCTION_MASTER",
        "limitations": [
            "The source reconciliation is BSE-led; NSE-only securities are not included.",
            "A single-session BSE code observation and five-session NSE token observation do not establish historical effective dates.",
            "No SECURITY_ID or LISTING_ID is assigned and no row is marked VERIFIED.",
            "BSE raw source identifier fields are preserved as BSE_SCRIP_CODE; no arithmetic conversion or generic CODE alias is applied.",
        ],
    }
    return security, listing, aliases, summary

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bse-validation", required=True)
    p.add_argument("--nse-lookback", required=True)
    p.add_argument("--output-dir", default="reports/identity_ledgers")
    a = p.parse_args()
    security, listing, aliases, summary = build_ledgers(_read(a.bse_validation), _read(a.nse_lookback))
    out = Path(a.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    security.to_csv(out / "security_identity_candidates.csv", index=False)
    listing.to_csv(out / "exchange_listing_candidates.csv", index=False)
    aliases.to_csv(out / "security_identifier_aliases.csv", index=False)
    (out / "identity_ledger_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))

if __name__ == "__main__":
    main()
