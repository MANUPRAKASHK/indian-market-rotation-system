#!/usr/bin/env python3
"""Build a read-only BSE Main Board candidate and NSE ISIN reconciliation report.

Downloads exchange reference masters in memory and writes review CSVs only to
the requested output directory. It never creates SECURITY_ID/LISTING_ID values,
never marks a listing VERIFIED, and never imports prices.
"""
from __future__ import annotations

import argparse
import gzip
import io
import re
import zipfile
from pathlib import Path

import pandas as pd
import requests

BSE_URL = "https://www.bseindia.com/downloads/Help/file/scrip.zip"
NSE_URL = "https://nsearchives.nseindia.com/content/cm/NSE_CM_security_{DDMMYYYY}.csv.gz"
SME_SERIES = {"M", "MT", "MS", "TS"}
NSE_SME_SERIES = {"SM", "ST", "SZ", "SO"}
NSE_MAINBOARD_SERIES = {"EQ", "BE", "BZ"}
ISIN_RE = re.compile(r"INE[A-Z0-9]{9}$")
ALIASES = {
    "CODE": {"CODE", "FININSTRMID", "SCRIPCODE", "SCRIP_CODE", "SECURITY_CODE"},
    "SYMBOL": {"SYMBOL", "TCKRSYMB", "INSTRUMENTCODE"},
    "NAME": {"NAME", "FININSTRMNM", "SCRIPNAME", "SCRIP_NAME", "SECURITY_NAME", "INSTRMNM"},
    "ISIN": {"ISIN", "ISINCODE", "ISIN_CODE"},
    "SERIES": {"SERIES", "SCTYSRS", "SERIESCODE"},
    "SECURITY_TYPE": {"SECURITY_TYPE", "SCTYTPFLG", "SECURITYTYPEFLAG", "SCTYTP"},
    "STATUS": {"STATUS", "SCTYSTSNRMLMKT", "INSTRUMENTSTATUSFLAG", "STTS"},
    "LISTING_DATE": {"LISTGDT", "LISTINGDATE", "LISTING_DATE"},
    "REMOVAL_DATE": {"RMVLDT", "REMOVALDATE", "REMOVAL_DATE"},
    "SEGMENT": {"SGMT", "SEGMENT"},
    "TRADABLE": {"TRADABLE", "PRTDTOTRAD", "TRADGPRTD", "PERMITTEDTOTRADE"},
    "NORMAL_MARKET_ELIGIBILITY": {"NORMAL_MARKET_ELIGIBILITY", "ELGBLTYNRMLMKT"},
    "BSE_MASTER_STATUS": {"BSE_MASTER_STATUS", "STS"},
    "BSE_DELETE_FLAG": {"BSE_DELETE_FLAG", "DELFLG"},
    "BSE_EXCHANGE_EXCLUSIVE_FLAG": {"BSE_EXCHANGE_EXCLUSIVE_FLAG", "XCHGEXCLSV"},
    "FINANCIAL_INSTRUMENT_TYPE": {"FINANCIAL_INSTRUMENT_TYPE", "FININSTRMTP"},
    "INSTRUMENT_TYPE": {"INSTRUMENT_TYPE", "INSTRMTP"},
}
REQUIRED_BSE = {"CODE", "SYMBOL", "NAME", "ISIN", "SERIES", "SECURITY_TYPE"}
REQUIRED_NSE = {"SYMBOL", "NAME", "ISIN", "SERIES", "SECURITY_TYPE"}


def _key(value):
    return re.sub(r"[^A-Z0-9]", "", str(value).strip().upper())


def normalize(frame):
    frame = frame.copy()
    rename = {}
    claimed_targets = set()
    for col in frame.columns:
        key = _key(col)
        for target, aliases in ALIASES.items():
            if key in {_key(x) for x in aliases} and target not in claimed_targets:
                rename[col] = target
                claimed_targets.add(target)
                break
    normalized = frame.rename(columns=rename)
    # Some exchange reference exports contain repeated headers/aliases. Keep
    # the first occurrence deterministically; do not allow duplicate labels
    # to turn a Series lookup into a DataFrame lookup downstream.
    normalized = normalized.loc[:, ~normalized.columns.duplicated(keep="first")]
    return normalized


def _csv(payload, label):
    try:
        return pd.read_csv(io.BytesIO(payload), dtype=str, keep_default_na=False)
    except Exception as exc:
        raise ValueError(f"Cannot parse {label} as CSV: {exc}") from exc


def parse_bse_zip(payload):
    if not zipfile.is_zipfile(io.BytesIO(payload)):
        raise ValueError("BSE Scrip Master response is not a ZIP archive")
    parsed = []
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        for name in zf.namelist():
            if name.endswith("/") or not name.lower().endswith(".csv"):
                continue
            raw = _csv(zf.read(name), name)
            frame = normalize(raw)
            if REQUIRED_BSE.issubset(frame.columns) and "BSE_EQ_SCRIP" in name.upper():
                parsed.append((name, frame))
    if len(parsed) != 1:
        raise ValueError(f"Expected one BSE_EQ_SCRIP master, found {len(parsed)}")
    return parsed[0]


def parse_nse_gzip(payload):
    try:
        raw_bytes = gzip.decompress(payload)
    except OSError as exc:
        raise ValueError(f"NSE security master is not a valid gzip file: {exc}") from exc
    raw = _csv(raw_bytes, "NSE CM MII Security File")
    frame = normalize(raw)
    missing = REQUIRED_NSE - set(frame.columns)
    if missing:
        raise ValueError(f"NSE MII file missing fields {sorted(missing)}; actual columns: {list(raw.columns)}")
    return frame, list(raw.columns)



def build_nse_mainboard_candidates(nse_frame, source_date):
    """Export every valid-ISIN NSE Main Board equity reference row, including NSE-only ISINs."""
    frame = _clean(normalize(nse_frame))
    equity = frame["SECURITY_TYPE"].eq("0")
    sme = frame["SERIES"].isin(NSE_SME_SERIES)
    mainboard_series = frame["SERIES"].isin(NSE_MAINBOARD_SERIES) | frame["SERIES"].str.fullmatch(r"[EX][0-9A-Z]").fillna(False)
    candidates = frame[equity & mainboard_series & ~sme].copy()
    candidates = candidates[candidates["ISIN"].str.fullmatch(ISIN_RE).fillna(False)].copy()
    candidates["EXCHANGE"] = "NSE"
    candidates["LISTING_SEGMENT"] = "MAIN_BOARD_CANDIDATE"
    candidates["SOURCE_DATE"] = str(source_date)
    candidates["VERIFICATION_STATUS"] = "PENDING_VERIFICATION"
    candidates["LISTING_ID"] = ""
    candidates["SECURITY_ID"] = ""
    return candidates.drop_duplicates(["ISIN", "CODE", "SYMBOL", "SERIES"]).reset_index(drop=True)

def _clean(frame):
    out = frame.copy()
    for col in ("CODE", "SYMBOL", "NAME", "ISIN", "SERIES", "SECURITY_TYPE", "STATUS", "FINANCIAL_INSTRUMENT_TYPE", "INSTRUMENT_TYPE", "NORMAL_MARKET_ELIGIBILITY",
                "BSE_MASTER_STATUS", "BSE_DELETE_FLAG", "BSE_EXCHANGE_EXCLUSIVE_FLAG",
                "LISTING_DATE", "REMOVAL_DATE", "SEGMENT", "TRADABLE"):
        if col not in out:
            out[col] = ""
        out[col] = out[col].astype(str).str.strip()
    out["ISIN"] = out["ISIN"].str.upper()
    out["SERIES"] = out["SERIES"].str.upper()
    out["SECURITY_TYPE"] = out["SECURITY_TYPE"].str.upper()
    return out


def build_reconciliation(bse_frame, nse_frame, bse_member, nse_columns,
                         bse_source_date="LATEST_IN_ARCHIVE", nse_source_date="UNSPECIFIED"):
    bse = _clean(normalize(bse_frame))
    nse_all = _clean(normalize(nse_frame))
    nse_equity = nse_all["SECURITY_TYPE"].str.upper().isin({"0", "EQ"})
    nse_sme_series = nse_all["SERIES"].str.upper().isin(NSE_SME_SERIES)
    nse_mainboard_series = nse_all["SERIES"].str.upper().isin(NSE_MAINBOARD_SERIES) | nse_all["SERIES"].str.upper().str.fullmatch(r"[EX][0-9A-Z]").fillna(False)
    nse_mainboard = nse_all[nse_equity & nse_mainboard_series & ~nse_sme_series].copy()
    nse = nse_mainboard.copy()
    bse["VALID_CODE"] = bse["CODE"].str.fullmatch(r"\d+").fillna(False)
    bse["VALID_ISIN"] = bse["ISIN"].str.fullmatch(ISIN_RE).fillna(False)
    bse["IS_EQ"] = bse["SECURITY_TYPE"].eq("EQ")
    bse["SME_SERIES_CANDIDATE"] = bse["SERIES"].isin(SME_SERIES)
    bse["MAIN_BOARD_CANDIDATE"] = (
        bse["IS_EQ"] & bse["VALID_CODE"] & bse["VALID_ISIN"] &
        ~bse["SME_SERIES_CANDIDATE"] & bse["SERIES"].ne("")
    )
    bse["QUARANTINE_REASON"] = ""
    bse.loc[~bse["IS_EQ"], "QUARANTINE_REASON"] = "NON_EQUITY_INSTRUMENT"
    bse.loc[bse["IS_EQ"] & bse["SME_SERIES_CANDIDATE"], "QUARANTINE_REASON"] = "SME_SERIES_HELD_OUT"
    bse.loc[bse["IS_EQ"] & ~bse["SME_SERIES_CANDIDATE"] & ~bse["VALID_CODE"], "QUARANTINE_REASON"] = "INVALID_BSE_SCRIP_CODE"
    bse.loc[bse["IS_EQ"] & ~bse["SME_SERIES_CANDIDATE"] & ~bse["VALID_ISIN"], "QUARANTINE_REASON"] = "MISSING_OR_INVALID_ISIN"
    bse.loc[bse["IS_EQ"] & bse["SERIES"].eq(""), "QUARANTINE_REASON"] = "MISSING_SERIES"

    nse = nse[nse["ISIN"].str.fullmatch(ISIN_RE).fillna(False)].copy()
    # One ISIN can have multiple market-series rows (e.g. EQ/BE/BL/IQ).
    # Keep only the primary Main Board series above, then collapse duplicate
    # rows only when they identify the same symbol/name. Distinct identities
    # under one ISIN remain ambiguous and are never guessed.
    series_priority = {"EQ": 0, "BE": 1, "BZ": 2}
    status_priority = {"2": 0, "5": 1, "1": 2, "4": 3, "6": 4, "3": 5}
    nse["__SERIES_PRIORITY"] = nse["SERIES"].map(series_priority).fillna(9)
    nse["__ELIGIBLE_PRIORITY"] = nse["NORMAL_MARKET_ELIGIBILITY"].eq("1").map({True: 0, False: 1})
    nse["__STATUS_PRIORITY"] = nse["STATUS"].map(status_priority).fillna(9)
    nse = nse.sort_values(["__ELIGIBLE_PRIORITY", "__SERIES_PRIORITY", "__STATUS_PRIORITY", "SYMBOL"])
    nse_counts = {}
    nse_rows = {}
    nse_identity_details = {}
    identity_columns = ["CODE", "SYMBOL", "NAME", "SERIES", "STATUS",
                        "NORMAL_MARKET_ELIGIBILITY", "TRADABLE"]
    for isin, group in nse.groupby("ISIN", sort=False):
        identities = group[["SYMBOL", "NAME"]].drop_duplicates()
        nse_counts[isin] = len(identities)
        nse_rows[isin] = group.iloc[0]
        nse_identity_details[isin] = (
            group[[col for col in identity_columns if col in group.columns]]
            .drop_duplicates().to_dict("records")
        )
    bse_candidate_counts = bse.loc[bse["MAIN_BOARD_CANDIDATE"]].groupby("ISIN").size().to_dict()

    output = []
    for row in bse[bse["MAIN_BOARD_CANDIDATE"]].itertuples(index=False):
        ncount = int(nse_counts.get(row.ISIN, 0))
        bcount = int(bse_candidate_counts.get(row.ISIN, 0))
        if bcount > 1:
            status = "AMBIGUOUS_DUPLICATE_BSE_ISIN"
        elif ncount == 1:
            status = "ISIN_MATCHED_TO_NSE_REFERENCE"
        elif ncount > 1:
            status = "AMBIGUOUS_DUPLICATE_NSE_ISIN"
        else:
            status = "BSE_CANDIDATE_NOT_FOUND_IN_NSE_REFERENCE"
        nr = nse_rows.get(row.ISIN)
        output.append({
            "BSE_SCRIP_CODE": row.CODE, "BSE_SYMBOL": row.SYMBOL, "BSE_COMPANY_NAME": row.NAME,
            "ISIN": row.ISIN, "BSE_SERIES": row.SERIES, "BSE_SECURITY_STATUS": row.STATUS,
            "BSE_LISTING_DATE": row.LISTING_DATE, "BSE_REMOVAL_DATE": row.REMOVAL_DATE,
            "BSE_SEGMENT_FIELD": row.SEGMENT, "BSE_TRADABLE_FLAG": row.TRADABLE,
            "BSE_MASTER_STATUS": row.BSE_MASTER_STATUS,
            "BSE_DELETE_FLAG": row.BSE_DELETE_FLAG,
            "BSE_EXCHANGE_EXCLUSIVE_FLAG": row.BSE_EXCHANGE_EXCLUSIVE_FLAG,
            "BSE_SOURCE_MEMBER": bse_member, "BSE_SOURCE_DATE": bse_source_date,
            "NSE_MATCH_COUNT": ncount, "NSE_SYMBOL": "" if nr is None else nr["SYMBOL"],
            "NSE_COMPANY_NAME": "" if nr is None else nr["NAME"],
            "NSE_SERIES": "" if nr is None else nr["SERIES"],
            "NSE_SECURITY_STATUS": "" if nr is None else nr["STATUS"],
            "NSE_IDENTITY_CANDIDATES_JSON": __import__("json").dumps(
                nse_identity_details.get(row.ISIN, []), separators=(",", ":")
            ),
            "NSE_SOURCE_DATE": nse_source_date, "RECONCILIATION_STATUS": status,
            "VERIFICATION_STATUS": "PENDING_VERIFICATION",
            "SECURITY_ID": "", "BSE_LISTING_ID": "", "NSE_LISTING_ID": "",
        })
    reconciled = pd.DataFrame(output)
    quarantine = bse[~bse["MAIN_BOARD_CANDIDATE"]].copy()
    quarantine["QUARANTINE_REASON"] = quarantine["QUARANTINE_REASON"].replace("", "NOT_MAIN_BOARD_CANDIDATE")
    bse_duplicate_samples = []
    for isin, group in bse[bse["MAIN_BOARD_CANDIDATE"]].groupby("ISIN"):
        if len(group) > 1 and len(bse_duplicate_samples) < 5:
            bse_duplicate_samples.append({"isin": isin, "rows": group[[c for c in ["CODE", "SYMBOL", "SERIES", "STATUS", "TRADABLE", "NORMAL_MARKET_ELIGIBILITY", "LISTING_DATE", "REMOVAL_DATE", "SctyTp", "FinInstrmTp", "InstrmTp", "Sts", "DelFlg", "XchgExclsv", "PrtdToTrad"] if c in group.columns]].head(8).to_dict("records")})
    nse_duplicate_samples = []
    for isin, group in nse.groupby("ISIN"):
        if len(group) > 1 and len(nse_duplicate_samples) < 8:
            nse_duplicate_samples.append({"isin": isin, "rows": group[["CODE", "SYMBOL", "SERIES", "STATUS", "NORMAL_MARKET_ELIGIBILITY", "TRADABLE", "SEGMENT"]].head(10).to_dict("records")})
    summary = {
        "bse_source_member": bse_member, "bse_source_date": bse_source_date,
        "nse_source_date": nse_source_date, "bse_rows": int(len(bse)),
        "bse_equity_rows": int(bse["IS_EQ"].sum()),
        "bse_main_board_candidate_rows": int(bse["MAIN_BOARD_CANDIDATE"].sum()),
        "bse_sme_series_rows": int((bse["IS_EQ"] & bse["SME_SERIES_CANDIDATE"]).sum()),
        "bse_equity_invalid_isin_rows": int((bse["IS_EQ"] & ~bse["VALID_ISIN"]).sum()),
        "bse_candidate_duplicate_isin_groups": int(sum(v > 1 for v in bse_candidate_counts.values())),
        "bse_candidate_tradable_counts": bse.loc[bse["MAIN_BOARD_CANDIDATE"], "TRADABLE"].value_counts().head(10).to_dict(),
        "bse_candidate_status_counts": bse.loc[bse["MAIN_BOARD_CANDIDATE"], "STATUS"].value_counts().head(10).to_dict(),
        "nse_reference_columns": list(nse_frame.columns),
        "nse_security_type_counts": nse_all["SECURITY_TYPE"].value_counts().head(20).to_dict(),
        "nse_financial_instrument_type_counts": nse_all["FINANCIAL_INSTRUMENT_TYPE"].value_counts().head(20).to_dict(),
        "nse_instrument_type_counts": nse_all["INSTRUMENT_TYPE"].value_counts().head(20).to_dict(),
        "nse_series_counts": nse_all["SERIES"].value_counts().head(30).to_dict(),
        "nse_mainboard_status_counts": nse_mainboard["STATUS"].value_counts().head(20).to_dict(),
        "nse_mainboard_normal_market_eligibility_counts": nse_mainboard["NORMAL_MARKET_ELIGIBILITY"].value_counts().head(10).to_dict(),
        "nse_mainboard_tradable_counts": nse_mainboard["TRADABLE"].value_counts().head(20).to_dict(),
        "nse_mainboard_segment_counts": nse_mainboard["SEGMENT"].value_counts().head(20).to_dict(),
        "nse_duplicate_isin_samples": nse_duplicate_samples,
        "bse_duplicate_isin_samples": bse_duplicate_samples,
        "nse_all_reference_rows": int(len(nse_all)),
        "nse_equity_instrument_rows_sctytp_0": int(nse_equity.sum()),
        "nse_sme_series_rows_sm_st_sz_so": int((nse_equity & nse_sme_series).sum()),
        "nse_mainboard_equity_reference_rows": int(len(nse_mainboard)),
        "nse_mainboard_series_counts": nse_mainboard["SERIES"].value_counts().head(20).to_dict(),
        "nse_rows_with_valid_isin": int(nse["ISIN"].str.fullmatch(ISIN_RE).fillna(False).sum()),
        "nse_rows": int(len(nse)), "nse_unique_isins": int(nse["ISIN"].nunique()),
        "isin_matched_candidates": int(reconciled["RECONCILIATION_STATUS"].eq("ISIN_MATCHED_TO_NSE_REFERENCE").sum()) if not reconciled.empty else 0,
        "bse_candidates_not_found_in_nse_reference": int(reconciled["RECONCILIATION_STATUS"].eq("BSE_CANDIDATE_NOT_FOUND_IN_NSE_REFERENCE").sum()) if not reconciled.empty else 0,
        "ambiguous_candidates": int(reconciled["RECONCILIATION_STATUS"].str.startswith("AMBIGUOUS").sum()) if not reconciled.empty else 0,
        "nse_duplicate_isin_groups": int(sum(v > 1 for v in nse_counts.values())),
        "nse_duplicate_mainboard_record_groups_same_symbol_or_name_collapsed": int(sum(len(g) > 1 for _, g in nse.groupby("ISIN"))),
        "classification_note": "NSE filter: SctyTp 0 (equities) and exclude SME series SM/ST/SZ/SO. BSE filter: SctyTpFlg EQ and exclude M/MT/MS/TS candidates. These are screening candidates only; no SECURITY_ID or LISTING_ID assigned and no listing marked VERIFIED.",
    }
    return reconciled, quarantine, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nse-date", default="04122026", help="NSE MII master date DDMMYYYY")
    parser.add_argument("--bse-url", default=BSE_URL)
    parser.add_argument("--nse-url", default="")
    parser.add_argument("--output-dir", default="reports/security_master_reconciliation")
    args = parser.parse_args()
    nse_url = args.nse_url or NSE_URL.format(DDMMYYYY=args.nse_date)
    headers = {"User-Agent": "Mozilla/5.0 Chrome/124 Safari/537.36", "Referer": "https://www.nseindia.com/"}
    bse_response = requests.get(args.bse_url, headers=headers, timeout=60)
    bse_response.raise_for_status()
    bse_member, bse_frame = parse_bse_zip(bse_response.content)
    nse_response = requests.get(nse_url, headers=headers, timeout=60)
    nse_response.raise_for_status()
    nse_frame, nse_columns = parse_nse_gzip(nse_response.content)
    bse_date_match = re.search(r"(\d{8})", bse_member)
    bse_date = bse_date_match.group(1) if bse_date_match else "UNKNOWN"
    reconciled, quarantine, summary = build_reconciliation(
        bse_frame, nse_frame, bse_member, nse_columns,
        bse_source_date=bse_date, nse_source_date=args.nse_date,
    )
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    reconciled.to_csv(output / "bse_main_board_candidates_nse_isin_reconciliation.csv", index=False)
    nse_candidates = build_nse_mainboard_candidates(nse_frame, args.nse_date)
    nse_candidates.to_csv(output / "nse_main_board_reference_candidates.csv", index=False)
    quarantine.to_csv(output / "bse_security_master_quarantine.csv", index=False)
    pd.Series(summary).to_json(output / "reconciliation_summary.json", indent=2)
    print("BSE/NSE reference reconciliation completed (review outputs only):")
    for key, value in summary.items():
        print(f"{key}: {value}")
    print(f"nse_main_board_candidate_rows: {len(nse_candidates)}")
    nse_unique_isins = nse_candidates["ISIN"].nunique()
    nse_unique_isins = nse_candidates["ISIN"].nunique()
    print(f"nse_main_board_unique_isins: {nse_unique_isins}")
    print(f"output_dir: {output}")
    print("No exchange source files or normalized security/price master were modified.")
    print("No SECURITY_ID/LISTING_ID assigned; no listing marked VERIFIED; no prices imported.")


if __name__ == "__main__":
    main()
