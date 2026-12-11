#!/usr/bin/env python3
"""Import user-supplied NSE/BSE EOD files through verified listing records.

The importer intentionally does not infer listing identity from company name,
symbol, series, or settlement group alone. Exchange code is preferred, with an
ISIN cross-check when both source and master provide one. Raw source files are
not rewritten; SHA-256 provenance is retained in the manifest.
"""
import argparse
import hashlib
import io
import re
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
MASTER = DATA / "reference" / "security_master.csv"
PRICES = DATA / "normalized" / "security_prices.parquet"
MANIFEST = DATA / "normalized" / "source_manifest.csv"
QUARANTINE = DATA / "normalized" / "price_quarantine.csv"
COVERAGE = DATA / "normalized" / "data_coverage.csv"
LISTING_STATUSES = {"ACTIVE", "SUSPENDED", "DELISTED", "MIGRATED"}
VERIFICATION_STATUSES = {"VERIFIED", "PENDING_VERIFICATION", "PROVISIONAL", "REJECTED"}
SESSION_STATUSES = {"OPEN", "SPECIAL_OPEN", "HOLIDAY", "CANCELLED", "UNKNOWN"}
PRICE_COLUMNS = ["TRADE_DATE", "SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE",
                 "LISTING_SEGMENT", "EXCHANGE_SECURITY_CODE", "SYMBOL", "SERIES",
                 "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME",
                 "PRICE_ADJUSTMENT_STATUS", "PRICE_SOURCE", "SOURCE_FILE_SHA256",
                 "VERIFICATION_STATUS"]
MANIFEST_COLUMNS = ["SOURCE_FILE", "SOURCE_FILE_SHA256", "EXCHANGE", "DATA_TYPE",
                    "REPORT_DATE", "INGESTED_AT_UTC", "ROW_COUNT", "ACCEPTED_COUNT",
                    "QUARANTINED_COUNT", "STATUS", "DETAIL"]
ALIASES = {
    # Legacy NSE/BSE bhavcopy and exchange UDiFF CM EOD column names.
    # These aliases do not establish identity; matching still requires a verified listing.
    "TRADE_DATE": ("TRADE_DATE", "TRADING_DATE", "TRD_DATE", "DATE", "DATE1", "TIMESTAMP", "TIMESTAMP_DATE", "TRADDT", "BIZDT"),
    "EXCHANGE_SECURITY_CODE": ("EXCHANGE_SECURITY_CODE", "SECURITY_CODE", "SC_CODE", "SCRIP_CODE", "INSTRUMENT", "FININSTRMID"),
    "ISIN": ("ISIN", "ISIN_CODE", "ISINCODE"), "SYMBOL": ("SYMBOL", "TICKER", "TRADING_SYMBOL", "TCKRSYMB"),
    "SERIES": ("SERIES", "SERIES_CODE", "SCTYSRS"), "OPEN": ("OPEN", "OPEN_PRICE", "OPEN_PRICE_(₹)", "OPNPRIC"),
    "HIGH": ("HIGH", "HIGH_PRICE", "HIGH_PRICE_(₹)", "HGHPRIC"),
    "LOW": ("LOW", "LOW_PRICE", "LOW_PRICE_(₹)", "LWPRIC"),
    "CLOSE": ("CLOSE", "CLOSE_PRICE", "CLOSE_PRICE_(₹)", "LAST_PRICE", "CLSPRIC"),
    "VOLUME": ("VOLUME", "TOTTRDQTY", "TOTAL_TRADED_QUANTITY", "NO_OF_SHRS", "NO_OF_SHARES", "TTLTRADGVOL"),
    "PRICE_ADJUSTMENT_STATUS": ("PRICE_ADJUSTMENT_STATUS",),
}


def _norm_columns(frame):
    frame = frame.copy()
    frame.columns = [re.sub(r"[^A-Z0-9]+", "_", str(c).strip().upper()).strip("_") for c in frame.columns]
    return frame


def normalize_columns(frame):
    frame = _norm_columns(frame)
    renames = {}
    for target, options in ALIASES.items():
        for option in options:
            key = re.sub(r"[^A-Z0-9]+", "_", option.strip().upper()).strip("_")
            if key in frame.columns:
                renames[key] = target
                break
    return frame.rename(columns=renames)


def validate_security_master(master):
    """Validate identities without merging records or inventing security IDs."""
    frame = _norm_columns(master)
    required = {"SECURITY_ID", "LISTING_ID", "ISIN", "EXCHANGE", "LISTING_SEGMENT",
                "EXCHANGE_SECURITY_CODE", "SYMBOL", "SERIES", "COMPANY_NAME", "EFFECTIVE_FROM",
                "EFFECTIVE_TO", "LISTING_STATUS", "VERIFICATION_STATUS", "SOURCE"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"security master missing columns: {sorted(missing)}")
    for col in ("EXCHANGE", "LISTING_SEGMENT", "LISTING_STATUS", "VERIFICATION_STATUS"):
        frame[col] = frame[col].astype(str).str.strip().str.upper()
    frame["EFFECTIVE_FROM"] = pd.to_datetime(frame["EFFECTIVE_FROM"], errors="coerce")
    frame["EFFECTIVE_TO"] = pd.to_datetime(frame["EFFECTIVE_TO"], errors="coerce")
    if frame[["SECURITY_ID", "LISTING_ID", "EXCHANGE", "LISTING_SEGMENT", "SOURCE"]].astype(str).apply(
            lambda col: col.str.strip().eq("").any()).any():
        raise ValueError("security master has blank mandatory identity/source fields")
    if not frame["EXCHANGE"].isin(["NSE", "BSE"]).all():
        raise ValueError("EXCHANGE must be NSE or BSE")
    if not frame["LISTING_SEGMENT"].isin(["MAIN_BOARD", "SME"]).all():
        raise ValueError("LISTING_SEGMENT must be MAIN_BOARD or SME")
    if not frame["LISTING_STATUS"].isin(LISTING_STATUSES).all():
        raise ValueError("Unsupported LISTING_STATUS")
    if not frame["VERIFICATION_STATUS"].isin(VERIFICATION_STATUSES).all():
        raise ValueError("Unsupported VERIFICATION_STATUS")
    if frame["EFFECTIVE_FROM"].isna().any() or frame["EFFECTIVE_TO"].lt(frame["EFFECTIVE_FROM"]).fillna(False).any():
        raise ValueError("Invalid security master effective date interval")
    if frame.duplicated(["LISTING_ID", "EFFECTIVE_FROM"], keep=False).any():
        raise ValueError("Duplicate LISTING_ID effective-date records")
    for _, group in frame.sort_values("EFFECTIVE_FROM").groupby("LISTING_ID"):
        previous_end = None
        for i, row in enumerate(group.itertuples(index=False)):
            start, end = row.EFFECTIVE_FROM, row.EFFECTIVE_TO
            if i and (pd.isna(previous_end) or start < previous_end):
                raise ValueError("Overlapping LISTING_ID effective-date records")
            previous_end = end
    # One security may have distinct NSE and BSE LISTING_IDs. A listing ID
    # must never change its underlying security or exchange. Its segment may
    # change over time (for example SME -> Main Board migration), but only
    # through adjacent, non-overlapping effective-date intervals validated above.
    for col in ("SECURITY_ID", "EXCHANGE"):
        if frame.groupby("LISTING_ID")[col].nunique().gt(1).any():
            raise ValueError(f"LISTING_ID maps to multiple {col} values")
    return frame


def validate_trading_calendar(calendar):
    frame = _norm_columns(calendar)
    required = {"EXCHANGE", "SESSION_DATE", "SESSION_STATUS", "SOURCE", "VERIFICATION_STATUS"}
    if required - set(frame.columns):
        raise ValueError(f"trading calendar missing columns: {sorted(required - set(frame.columns))}")
    frame["EXCHANGE"] = frame["EXCHANGE"].astype(str).str.strip().str.upper()
    frame["SESSION_STATUS"] = frame["SESSION_STATUS"].astype(str).str.strip().str.upper()
    frame["VERIFICATION_STATUS"] = frame["VERIFICATION_STATUS"].astype(str).str.strip().str.upper()
    frame["SESSION_DATE"] = pd.to_datetime(frame["SESSION_DATE"], errors="coerce")
    if frame["SESSION_DATE"].isna().any() or not frame["EXCHANGE"].isin(["NSE", "BSE"]).all():
        raise ValueError("Invalid calendar exchange or session date")
    if not frame["SESSION_STATUS"].isin(SESSION_STATUSES).all():
        raise ValueError("Unsupported SESSION_STATUS")
    if not frame["VERIFICATION_STATUS"].isin(VERIFICATION_STATUSES).all():
        raise ValueError("Unsupported calendar VERIFICATION_STATUS")
    if frame["SOURCE"].astype(str).str.strip().eq("").any():
        raise ValueError("Calendar source is required")
    if frame.duplicated(["EXCHANGE", "SESSION_DATE"], keep=False).any():
        raise ValueError("Duplicate EXCHANGE/SESSION_DATE calendar rows")
    return frame


def validate_listing_history(history):
    """Validate exchange-specific IPO/listing observations without date substitution."""
    frame = _norm_columns(history)
    required = {"LISTING_ID", "SECURITY_ID", "EXCHANGE", "LISTING_DATE", "LISTING_PRICE",
                "LISTING_DAY_HIGH", "LISTING_DAY_LOW", "LISTING_DAY_CLOSE", "EXCHANGE_SECURITY_CODE",
                "LISTING_SEGMENT", "SOURCE", "VERIFICATION_STATUS"}
    if required - set(frame.columns):
        raise ValueError(f"listing history missing columns: {sorted(required - set(frame.columns))}")
    frame["EXCHANGE"] = frame["EXCHANGE"].astype(str).str.strip().str.upper()
    frame["LISTING_SEGMENT"] = frame["LISTING_SEGMENT"].astype(str).str.strip().str.upper()
    frame["VERIFICATION_STATUS"] = frame["VERIFICATION_STATUS"].astype(str).str.strip().str.upper()
    frame["LISTING_DATE"] = pd.to_datetime(frame["LISTING_DATE"], errors="coerce")
    for col in ("LISTING_PRICE", "LISTING_DAY_HIGH", "LISTING_DAY_LOW", "LISTING_DAY_CLOSE"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    if frame["LISTING_DATE"].isna().any():
        raise ValueError("Listing date is required and must be valid")
    if frame.duplicated(["LISTING_ID", "EXCHANGE"], keep=False).any():
        raise ValueError("Duplicate exchange listing history record")
    verified = frame[frame["VERIFICATION_STATUS"].eq("VERIFIED")]
    for row in verified.itertuples(index=False):
        if pd.notna(row.LISTING_DAY_HIGH) and pd.notna(row.LISTING_DAY_LOW) and row.LISTING_DAY_HIGH < row.LISTING_DAY_LOW:
            raise ValueError("Listing-day high is below low")
        if pd.notna(row.LISTING_DAY_CLOSE) and pd.notna(row.LISTING_DAY_LOW) and row.LISTING_DAY_CLOSE < row.LISTING_DAY_LOW:
            raise ValueError("Listing-day close is below low")
        if pd.notna(row.LISTING_DAY_CLOSE) and pd.notna(row.LISTING_DAY_HIGH) and row.LISTING_DAY_CLOSE > row.LISTING_DAY_HIGH:
            raise ValueError("Listing-day close is above high")
    return frame


def validate_corporate_actions(actions):
    frame = _norm_columns(actions)
    required = {"SECURITY_ID", "LISTING_ID", "ACTION_TYPE", "EX_DATE", "ADJUSTMENT_FACTOR",
                "SOURCE", "VERIFICATION_STATUS"}
    if required - set(frame.columns):
        raise ValueError(f"corporate actions missing columns: {sorted(required - set(frame.columns))}")
    frame["EX_DATE"] = pd.to_datetime(frame["EX_DATE"], errors="coerce")
    frame["ADJUSTMENT_FACTOR"] = pd.to_numeric(frame["ADJUSTMENT_FACTOR"], errors="coerce")
    frame["VERIFICATION_STATUS"] = frame["VERIFICATION_STATUS"].astype(str).str.upper().str.strip()
    if frame["EX_DATE"].isna().any() or frame["ADJUSTMENT_FACTOR"].le(0).any() or frame["ADJUSTMENT_FACTOR"].isna().any():
        raise ValueError("Corporate action needs a valid ex-date and positive adjustment factor")
    return frame


def adjust_prices_asof(prices, actions, as_of_date):
    """Apply verified supplied factors to pre-ex-date prices for one point-in-time view.

    ADJUSTMENT_FACTOR is the multiplier to apply to historical price fields. This
    helper does not infer split/bonus/dividend factors from event descriptions.
    """
    p = prices.copy()
    p["TRADE_DATE"] = pd.to_datetime(p["TRADE_DATE"], errors="coerce")
    cutoff = pd.Timestamp(as_of_date)
    p = p[p["TRADE_DATE"].le(cutoff)].copy()
    action = validate_corporate_actions(actions)
    action = action[action["VERIFICATION_STATUS"].eq("VERIFIED") &
                    action["SOURCE"].notna() & action["SOURCE"].astype(str).str.strip().ne("") &
                    action["EX_DATE"].le(cutoff)]
    for col in ("OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"):
        if col in p:
            p[col] = pd.to_numeric(p[col], errors="coerce").astype("float64")
    for listing, group in p.groupby("LISTING_ID"):
        statuses = group["PRICE_ADJUSTMENT_STATUS"].astype(str).str.upper().unique()
        if len(statuses) != 1 or statuses[0] not in {"UNADJUSTED", "UNKNOWN"}:
            raise ValueError(f"Cannot apply factors to mixed or already adjusted listing {listing}")
        relevant = action[action["LISTING_ID"].astype(str).eq(str(listing))]
        for corporate_action in relevant.itertuples(index=False):
            historical = p["LISTING_ID"].astype(str).eq(str(listing)) & p["TRADE_DATE"].lt(corporate_action.EX_DATE)
            factor = float(corporate_action.ADJUSTMENT_FACTOR)
            for col in ("OPEN", "HIGH", "LOW", "CLOSE"):
                if col in p:
                    p.loc[historical, col] = pd.to_numeric(p.loc[historical, col], errors="coerce") * factor
            if "VOLUME" in p:
                p.loc[historical, "VOLUME"] = pd.to_numeric(p.loc[historical, "VOLUME"], errors="coerce") / factor
        if not relevant.empty:
            p.loc[p["LISTING_ID"].astype(str).eq(str(listing)), "PRICE_ADJUSTMENT_STATUS"] = "ADJUSTED"
    return p


def calculate_coverage(prices, security_master, calendar):
    """Summarize verified source coverage; never infer holidays from absent prices."""
    p, sm, cal = prices.copy(), validate_security_master(security_master), validate_trading_calendar(calendar)
    p["TRADE_DATE"] = pd.to_datetime(p["TRADE_DATE"], errors="coerce")
    rows = []
    for exchange in ("NSE", "BSE"):
        sessions = cal[(cal["EXCHANGE"].eq(exchange)) & cal["SESSION_STATUS"].isin(["OPEN", "SPECIAL_OPEN"]) &
                       cal["VERIFICATION_STATUS"].eq("VERIFIED") & cal["SOURCE"].astype(str).str.strip().ne("")]
        listings = sm[(sm["EXCHANGE"].eq(exchange)) & sm["VERIFICATION_STATUS"].eq("VERIFIED")]
        exchange_prices = p[(p["EXCHANGE"].eq(exchange)) & p["VERIFICATION_STATUS"].eq("VERIFIED")]
        for segment in ("MAIN_BOARD", "SME"):
            segment_listings = listings[listings["LISTING_SEGMENT"].eq(segment)]
            segment_prices = exchange_prices[exchange_prices["LISTING_SEGMENT"].eq(segment)]
            active_expectations = 0
            missing_observations = 0
            for session in sessions["SESSION_DATE"]:
                active = segment_listings[(segment_listings["EFFECTIVE_FROM"].le(session)) &
                                          (segment_listings["EFFECTIVE_TO"].isna() | segment_listings["EFFECTIVE_TO"].gt(session)) &
                                          segment_listings["LISTING_STATUS"].eq("ACTIVE")]
                active_expectations += len(active)
                present = set(segment_prices.loc[segment_prices["TRADE_DATE"].eq(session), "LISTING_ID"].astype(str))
                missing_observations += sum(1 for listing in active["LISTING_ID"].astype(str) if listing not in present)
            calendar_dates = set(sessions["SESSION_DATE"])
            completed_sessions = segment_prices.loc[segment_prices["TRADE_DATE"].isin(calendar_dates), "TRADE_DATE"].nunique()
            rows.append({"EXCHANGE": exchange, "LISTING_SEGMENT": segment,
                         "FIRST_PRICE_DATE": segment_prices["TRADE_DATE"].min() if not segment_prices.empty else pd.NaT,
                         "LAST_PRICE_DATE": segment_prices["TRADE_DATE"].max() if not segment_prices.empty else pd.NaT,
                         "PRICE_OBSERVATIONS": len(segment_prices), "COMPLETED_SESSIONS": completed_sessions,
                         "OPEN_CALENDAR_SESSIONS": len(sessions), "VERIFIED_LISTINGS": segment_listings["LISTING_ID"].nunique(),
                         "EXPECTED_LISTING_SESSIONS": active_expectations, "MISSING_PRICE_OBSERVATIONS": missing_observations,
                         "CALENDAR_VERIFICATION_STATUS": "AVAILABLE" if not sessions.empty else "NOT AVAILABLE",
                         "ADJUSTMENT_BASIS": ";".join(sorted(segment_prices["PRICE_ADJUSTMENT_STATUS"].dropna().astype(str).unique())) or "NOT AVAILABLE",
                         "COVERAGE_STATUS": "AVAILABLE" if not missing_observations and active_expectations else "PARTIAL OR NOT AVAILABLE"})
    return pd.DataFrame(rows)


def read_source_files(paths):
    """Yield (path, bytes, dataframe) for CSV files and CSV members in ZIPs."""
    for path_text in paths:
        path = Path(path_text)
        raw = path.read_bytes()
        members = [(path.name, raw)]
        if zipfile.is_zipfile(io.BytesIO(raw)):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                members = [(f"{path.name}:{name}", archive.read(name))
                           for name in archive.namelist() if name.lower().endswith(".csv")]
        for member_name, payload in members:
            try:
                frame = pd.read_csv(io.BytesIO(payload), encoding="utf-8-sig", dtype=str, keep_default_na=False)
            except UnicodeDecodeError:
                frame = pd.read_csv(io.BytesIO(payload), encoding="latin-1", dtype=str, keep_default_na=False)
            yield member_name, payload, normalize_columns(frame)


def _security_matches(master, row, exchange, day, segment="MAIN_BOARD"):
    active = master[(master["EXCHANGE"].eq(exchange)) &
                    (master["EFFECTIVE_FROM"].le(day)) &
                    (master["EFFECTIVE_TO"].isna() | master["EFFECTIVE_TO"].gt(day))]
    code = str(row.get("EXCHANGE_SECURITY_CODE", "")).strip()
    isin = str(row.get("ISIN", "")).strip().upper()
    if code and code.lower() != "nan":
        candidates = active[active["EXCHANGE_SECURITY_CODE"].astype(str).str.strip().eq(code)]
    elif isin and isin.lower() != "nan":
        candidates = active[active["ISIN"].astype(str).str.upper().eq(isin)]
    else:
        return active.iloc[0:0], "NO AUTHORITATIVE LISTING KEY"
    if isin and isin.lower() != "nan":
        candidates = candidates[candidates["ISIN"].astype(str).str.upper().eq(isin)]
    if candidates.empty:
        return candidates, "NO EFFECTIVE SECURITY MASTER MATCH"
    candidates = candidates[candidates["LISTING_SEGMENT"].eq(segment)]
    if candidates.empty:
        return candidates, "LISTING SEGMENT EXCLUDED FROM CURRENT IMPORT SCOPE"
    if len(candidates) != 1:
        return candidates, "AMBIGUOUS EFFECTIVE SECURITY MASTER MATCH"
    if candidates.iloc[0]["VERIFICATION_STATUS"] != "VERIFIED":
        return candidates, "LISTING IDENTITY NOT VERIFIED"
    return candidates, ""


def import_price_files(paths, exchange, master, existing=None, ingested_at=None, replace_sources=()):
    """Normalize and merge files; source replacement is explicit and fail-closed."""
    exchange = str(exchange).strip().upper()
    if exchange not in {"NSE", "BSE"}:
        raise ValueError("exchange must be NSE or BSE")
    sm = validate_security_master(master)
    rows, rejects, logs = [], [], []
    for source_name, payload, frame in read_source_files(paths):
        digest = hashlib.sha256(payload).hexdigest()
        accepted = 0
        file_rejects = []
        for row_number, source_row in frame.iterrows():
            row = source_row.to_dict()
            date = pd.to_datetime(row.get("TRADE_DATE"), errors="coerce")
            reason = ""
            if pd.isna(date):
                reason = "INVALID TRADE DATE"
            else:
                matches, reason = _security_matches(sm, row, exchange, date, segment="MAIN_BOARD")
            close = pd.to_numeric(pd.Series([row.get("CLOSE")]), errors="coerce").iloc[0]
            if not reason and (pd.isna(close) or close <= 0):
                reason = "INVALID OR MISSING CLOSE"
            if not reason:
                numeric = {key: pd.to_numeric(pd.Series([row.get(key)]), errors="coerce").iloc[0]
                           for key in ("OPEN", "HIGH", "LOW", "VOLUME")}
                o, h, l, volume = (numeric[k] for k in ("OPEN", "HIGH", "LOW", "VOLUME"))
                if pd.notna(volume) and volume < 0:
                    reason = "NEGATIVE VOLUME"
                elif all(pd.notna(v) for v in (o, h, l)) and (h < max(o, close) or l > min(o, close) or h < l):
                    reason = "INVALID OHLC RELATIONSHIP"
                elif any(pd.notna(v) and v <= 0 for v in (o, h, l)):
                    reason = "NON-POSITIVE OHLC VALUE"
            if reason:
                file_rejects.append({"SOURCE_FILE": source_name, "SOURCE_ROW": int(row_number) + 2,
                                     "EXCHANGE": exchange, "REASON": reason, **row})
                continue
            listing = matches.iloc[0]
            record = {key: row.get(key, pd.NA) for key in PRICE_COLUMNS}
            record.update({"TRADE_DATE": date.normalize(), "SECURITY_ID": listing["SECURITY_ID"],
                           "LISTING_ID": listing["LISTING_ID"], "ISIN": listing["ISIN"],
                           "EXCHANGE": exchange, "LISTING_SEGMENT": listing["LISTING_SEGMENT"],
                           "EXCHANGE_SECURITY_CODE": listing["EXCHANGE_SECURITY_CODE"],
                           "SYMBOL": listing["SYMBOL"], "SERIES": listing["SERIES"],
                           "CLOSE": close, "PRICE_SOURCE": source_name,
                           "SOURCE_FILE_SHA256": digest, "VERIFICATION_STATUS": "VERIFIED"})
            if pd.isna(record["PRICE_ADJUSTMENT_STATUS"]):
                record["PRICE_ADJUSTMENT_STATUS"] = "UNKNOWN"
            for key in ("OPEN", "HIGH", "LOW", "VOLUME"):
                record[key] = pd.to_numeric(pd.Series([record[key]]), errors="coerce").iloc[0]
            rows.append(record)
            accepted += 1
        rejects.extend(file_rejects)
        report_dates = pd.to_datetime(frame.get("TRADE_DATE", pd.Series(dtype=object)), errors="coerce").dropna()
        logs.append({"SOURCE_FILE": source_name, "SOURCE_FILE_SHA256": digest, "EXCHANGE": exchange,
                     "DATA_TYPE": "EOD_PRICES", "REPORT_DATE": report_dates.max() if len(report_dates) else pd.NaT,
                     "INGESTED_AT_UTC": ingested_at or pd.Timestamp.now(tz="UTC").isoformat(),
                     "ROW_COUNT": len(frame), "ACCEPTED_COUNT": accepted,
                     "QUARANTINED_COUNT": len(file_rejects),
                     "STATUS": "IMPORTED" if not file_rejects else "PARTIAL",
                     "DETAIL": "; ".join(sorted({x["REASON"] for x in file_rejects}))})
    incoming = pd.DataFrame(rows, columns=PRICE_COLUMNS)
    quarantine = pd.DataFrame(rejects) if rejects else pd.DataFrame(columns=["SOURCE_FILE", "SOURCE_ROW", "EXCHANGE", "REASON"])
    old = pd.DataFrame(columns=PRICE_COLUMNS) if existing is None else existing.copy()
    if "TRADE_DATE" in old:
        old["TRADE_DATE"] = pd.to_datetime(old["TRADE_DATE"], errors="coerce")
    replace_sources = {str(value) for value in replace_sources}
    if replace_sources:
        batch_sources = set(incoming.get("PRICE_SOURCE", pd.Series(dtype=str)).astype(str))
        unknown_sources = replace_sources - batch_sources
        if unknown_sources:
            raise ValueError(f"replacement sources are not present in this batch: {sorted(unknown_sources)}")
        failed_sources = {item["SOURCE_FILE"] for item in logs if item["QUARANTINED_COUNT"]}
        if replace_sources & failed_sources:
            raise ValueError("corrected source has rejected rows; previous observations were preserved")
        if "PRICE_SOURCE" in old:
            old = old[~old["PRICE_SOURCE"].astype(str).isin(replace_sources)].copy()
        for item in logs:
            if item["SOURCE_FILE"] in replace_sources:
                item["STATUS"] = "REPROCESSED"
                item["DETAIL"] = "Explicitly replaced prior rows for this exact source name"
    old = old.reindex(columns=PRICE_COLUMNS)
    old["_PREEXISTING"] = True
    incoming["_PREEXISTING"] = False
    combined = pd.concat([old, incoming], ignore_index=True)
    key = ["TRADE_DATE", "LISTING_ID"]
    if not combined.empty:
        conflicts, keep = [], []
        for _, group in combined.groupby(key, dropna=False, sort=False):
            values = group["CLOSE"].dropna().astype(float).unique()
            price_fields = [c for c in ("OPEN", "HIGH", "LOW", "CLOSE", "VOLUME", "PRICE_ADJUSTMENT_STATUS") if c in group]
            if len(values) > 1 or group[price_fields].drop_duplicates().shape[0] > 1:
                prior = group[group["_PREEXISTING"].eq(True)]
                new_rows = group[group["_PREEXISTING"].eq(False)]
                prior_consistent = not prior.empty and prior[price_fields].drop_duplicates().shape[0] == 1
                reason = "CONFLICTING CLOSE FOR TRADE_DATE/LISTING_ID" if len(values) > 1 else "CONFLICTING PRICE FIELDS FOR TRADE_DATE/LISTING_ID"
                if prior_consistent:
                    keep.append(prior.iloc[-1].drop(labels=["_PREEXISTING"]).to_dict())
                    conflict_rows = new_rows.to_dict("records")
                else:
                    conflict_rows = group.to_dict("records")
                for item in conflict_rows:
                    item["REASON"] = reason
                conflicts.extend(conflict_rows)
            else:
                keep.append(group.iloc[-1].drop(labels=["_PREEXISTING"]).to_dict())
        if conflicts:
            conflict_frame = pd.DataFrame(conflicts)
            quarantine = pd.concat([quarantine, conflict_frame], ignore_index=True, sort=False)
            combined = pd.DataFrame(keep, columns=PRICE_COLUMNS)
        else:
            combined = pd.DataFrame(keep, columns=PRICE_COLUMNS)
        combined = combined.sort_values(key).reset_index(drop=True)
    else:
        combined = pd.DataFrame(columns=PRICE_COLUMNS)
    if replace_sources:
        quarantined_sources = set()
        for column in ("SOURCE_FILE", "PRICE_SOURCE"):
            if column in quarantine:
                quarantined_sources.update(quarantine[column].dropna().astype(str))
        replaced_conflicts = quarantined_sources & replace_sources
        if replaced_conflicts:
            raise ValueError(f"corrected source has conflicting rows; previous observations were preserved: {sorted(replaced_conflicts)}")
    return combined, quarantine, pd.DataFrame(logs, columns=MANIFEST_COLUMNS)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exchange", required=True, choices=["NSE", "BSE"])
    parser.add_argument("--master", default=str(MASTER))
    parser.add_argument("--prices", default=str(PRICES))
    parser.add_argument("--manifest", default=str(MANIFEST))
    parser.add_argument("--quarantine", default=str(QUARANTINE))
    parser.add_argument("--calendar", default=str(DATA / "reference" / "trading_calendar.csv"))
    parser.add_argument("--coverage", default=str(COVERAGE))
    parser.add_argument("--dry-run", action="store_true", help="validate and report without writing data files")
    parser.add_argument("--replace-source", action="append", default=[],
                        help="explicitly reprocess a source name; ZIP member syntax is archive.zip:member.csv")
    parser.add_argument("--validation-report", help="optional CSV report path for --dry-run")
    parser.add_argument("files", nargs="+", help="CSV/ZIP input files")
    args = parser.parse_args()
    master = pd.read_csv(args.master, dtype=str, keep_default_na=False)
    existing = pd.read_parquet(args.prices) if Path(args.prices).exists() else None
    prices, quarantine, manifest = import_price_files(args.files, args.exchange, master, existing,
                                                      replace_sources=args.replace_source)
    if args.dry_run:
        report = manifest.copy()
        rejected_counts = quarantine.groupby("SOURCE_FILE").size().to_dict() if "SOURCE_FILE" in quarantine else {}
        if not report.empty:
            report["CONFLICT_OR_REJECT_COUNT"] = report["SOURCE_FILE"].map(rejected_counts).fillna(0).astype(int)
            report["VALIDATION_STATUS"] = report.apply(
                lambda row: "REVIEW REQUIRED" if row["CONFLICT_OR_REJECT_COUNT"] else
                "VALID" if row["ACCEPTED_COUNT"] == row["ROW_COUNT"] else "PARTIAL", axis=1)
        if args.validation_report:
            target = Path(args.validation_report)
            target.parent.mkdir(parents=True, exist_ok=True)
            report.to_csv(target, index=False)
        for row in report.itertuples(index=False):
            print(f"{row.VALIDATION_STATUS}: {row.SOURCE_FILE} rows={row.ROW_COUNT} accepted={row.ACCEPTED_COUNT} rejected={row.CONFLICT_OR_REJECT_COUNT}")
        print(f"DRY RUN: existing rows={0 if existing is None else len(existing)}; proposed rows={len(prices)}; no data files changed")
        return 1 if not quarantine.empty else 0
    for path in (args.prices, args.manifest, args.quarantine):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    prices.to_parquet(args.prices, index=False)
    previous_manifest = pd.read_csv(args.manifest) if Path(args.manifest).exists() else pd.DataFrame(columns=MANIFEST_COLUMNS)
    pd.concat([previous_manifest, manifest], ignore_index=True).drop_duplicates(
        ["SOURCE_FILE_SHA256", "EXCHANGE", "DATA_TYPE"], keep="last").to_csv(args.manifest, index=False)
    try:
        previous_quarantine = pd.read_csv(args.quarantine) if Path(args.quarantine).exists() else pd.DataFrame()
    except pd.errors.EmptyDataError:
        previous_quarantine = pd.DataFrame()
    pd.concat([previous_quarantine, quarantine], ignore_index=True, sort=False).to_csv(args.quarantine, index=False)
    if Path(args.calendar).exists():
        calendar = pd.read_csv(args.calendar)
        coverage = calculate_coverage(prices, master, calendar)
        Path(args.coverage).parent.mkdir(parents=True, exist_ok=True)
        coverage.to_csv(args.coverage, index=False)
    print(f"Accepted total price observations: {len(prices)}; quarantined this import: {len(quarantine)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
