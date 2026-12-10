#!/usr/bin/env python3
"""Import arbitrary date-wise index CSV/ZIP files without replacing index_master."""
import argparse
import hashlib
import io
import re
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
MASTER = DATA / "index_master.csv"
MANIFEST = DATA / "normalized" / "index_source_manifest.csv"
QUARANTINE = DATA / "normalized" / "index_quarantine.csv"
SCHEMA = ["DATE", "INDEX", "PREV_CLOSE", "OPEN", "HIGH", "LOW", "CLOSE", "HI_52_WK", "LO_52_WK", "CATEGORY"]
ALIASES = {"DATE": ("DATE", "TRADE_DATE", "AS_OF_DATE", "DATE1", "TIMESTAMP", "TRADDT"),
           "INDEX": ("INDEX", "INDEX_NAME", "INDEX_NAME_", "IDXNAME"),
           "PREV_CLOSE": ("PREV_CLOSE", "PREVIOUS_CLOSE", "PRVCLSG"),
           "OPEN": ("OPEN", "OPEN_INDEX_VAL", "OPNINDXVAL"),
           "HIGH": ("HIGH", "HIGH_INDEX_VAL", "HIGHINDXVAL"),
           "LOW": ("LOW", "LOW_INDEX_VAL", "LOWINDXVAL"),
           "CLOSE": ("CLOSE", "CLOSE_INDEX_VAL", "CLOSING_INDEX_VALUE", "CLSINDXVAL"),
           "HI_52_WK": ("HI_52_WK", "52_WEEK_HIGH", "INDEX_52W_HIGH", "HIGH52W"),
           "LO_52_WK": ("LO_52_WK", "52_WEEK_LOW", "INDEX_52W_LOW", "LOW52W"),
           "CATEGORY": ("CATEGORY", "INDEX_CATEGORY", "INDEX_TYPE")}


def _normalise(frame):
    frame = frame.copy(); frame.columns = [re.sub(r"[^A-Z0-9]+", "_", str(c).strip().upper()).strip("_") for c in frame.columns]
    rename = {}
    for target, options in ALIASES.items():
        found = next((re.sub(r"[^A-Z0-9]+", "_", x.strip().upper()).strip("_") for x in options
                      if re.sub(r"[^A-Z0-9]+", "_", x.strip().upper()).strip("_") in frame.columns), None)
        if found: rename[found] = target
    return frame.rename(columns=rename)


def _load_file(path):
    path = Path(path); raw = path.read_bytes(); digest = hashlib.sha256(raw).hexdigest()
    parts = [(path.name, raw)]
    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            parts = [(f"{path.name}:{name}", archive.read(name)) for name in archive.namelist() if name.lower().endswith(".csv")]
    for name, content in parts:
        try: frame = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False, encoding="utf-8-sig")
        except UnicodeDecodeError: frame = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False, encoding="latin-1")
        yield name, digest, _normalise(frame)


def import_index_files(paths, existing=None, replace_observations=False):
    incoming, rejected, manifest = [], [], []
    for name, digest, frame in (item for path in paths for item in _load_file(path)):
        required = {"DATE", "INDEX", "CLOSE"}
        missing = required - set(frame.columns)
        if missing:
            raise ValueError(f"{name} missing index fields: {sorted(missing)}")
        for col in SCHEMA:
            if col not in frame: frame[col] = "" if col == "CATEGORY" else pd.NA
        frame["DATE"] = pd.to_datetime(frame["DATE"], errors="coerce")
        frame["INDEX"] = frame["INDEX"].astype(str).str.strip()
        for col in SCHEMA:
            if col not in {"DATE", "INDEX", "CATEGORY"}:
                frame[col] = pd.to_numeric(frame[col], errors="coerce")
        accepted = 0; bad = []
        for i, row in frame.iterrows():
            reason = ""
            if pd.isna(row["DATE"]) or not row["INDEX"]: reason = "INVALID DATE OR INDEX NAME"
            elif pd.isna(row["CLOSE"]) or row["CLOSE"] <= 0: reason = "INVALID OR MISSING CLOSE"
            elif all(pd.notna(row[x]) for x in ("OPEN", "HIGH", "LOW")) and (row["HIGH"] < max(row["OPEN"], row["CLOSE"]) or row["LOW"] > min(row["OPEN"], row["CLOSE"]) or row["HIGH"] < row["LOW"]):
                reason = "INVALID OHLC RELATIONSHIP"
            if reason:
                bad.append({"SOURCE_FILE": name, "SOURCE_ROW": int(i)+2, "REASON": reason, **row.to_dict()})
                continue
            record = {col: row[col] for col in SCHEMA}; record["CATEGORY"] = row["CATEGORY"] or "NOT AVAILABLE"
            record["SOURCE_FILE"] = name; record["SOURCE_FILE_SHA256"] = digest
            incoming.append(record); accepted += 1
        rejected.extend(bad)
        report_dates = frame["DATE"].dropna()
        manifest.append({"SOURCE_FILE": name, "SOURCE_FILE_SHA256": digest,
                         "REPORT_DATE": report_dates.max() if not report_dates.empty else pd.NaT,
                         "ROW_COUNT": len(frame), "ACCEPTED_COUNT": accepted, "QUARANTINED_COUNT": len(bad),
                         "STATUS": "IMPORTED" if not bad else "PARTIAL"})
    old = pd.DataFrame(columns=SCHEMA) if existing is None else existing.copy()
    old["DATE"] = pd.to_datetime(old.get("DATE"), errors="coerce")
    new = pd.DataFrame(incoming)
    if replace_observations and not old.empty and not new.empty:
        replacement_keys = set(zip(new["DATE"], new["INDEX"]))
        old = old[~old.apply(lambda row: (row["DATE"], row["INDEX"]) in replacement_keys, axis=1)].copy()
    old["_PREEXISTING"] = True
    new["_PREEXISTING"] = False
    combined = pd.concat([old, new], ignore_index=True, sort=False)
    conflict_rows, keep = [], []
    if not combined.empty:
        for _, group in combined.groupby(["DATE", "INDEX"], dropna=False, sort=False):
            core = [x for x in ("PREV_CLOSE", "OPEN", "HIGH", "LOW", "CLOSE", "HI_52_WK", "LO_52_WK") if x in group]
            if group[core].drop_duplicates().shape[0] > 1:
                prior = group[group["_PREEXISTING"].eq(True)]
                new_rows = group[group["_PREEXISTING"].eq(False)]
                prior_consistent = not prior.empty and prior[core].drop_duplicates().shape[0] == 1
                values = group["CLOSE"].dropna().astype(float).unique()
                reason = "CONFLICTING CLOSE FOR DATE/INDEX" if len(values) > 1 else "CONFLICTING INDEX FIELDS FOR DATE/INDEX"
                if prior_consistent:
                    keep.append(prior.iloc[-1].drop(labels=["_PREEXISTING"]).to_dict())
                    conflict_rows.extend([{**row, "REASON": reason} for row in new_rows.drop(columns=["_PREEXISTING"]).to_dict("records")])
                else:
                    conflict_rows.extend([{**row, "REASON": reason} for row in group.drop(columns=["_PREEXISTING"]).to_dict("records")])
            else:
                selected = group.iloc[-1].drop(labels=["_PREEXISTING"]).to_dict()
                categories = group["CATEGORY"].dropna().astype(str)
                categories = categories[~categories.str.strip().isin(["", "NOT AVAILABLE", "nan"])]
                if not categories.empty:
                    selected["CATEGORY"] = categories.iloc[-1]
                keep.append(selected)
        result = pd.DataFrame(keep)
        if result.empty:
            result = pd.DataFrame(columns=SCHEMA)
        else:
            result = result[SCHEMA].sort_values(["DATE", "INDEX"]).reset_index(drop=True)
    else:
        result = pd.DataFrame(columns=SCHEMA)
    quarantine = pd.DataFrame(rejected + conflict_rows) if rejected or conflict_rows else pd.DataFrame(columns=["SOURCE_FILE", "SOURCE_ROW", "REASON"])
    if replace_observations and not quarantine.empty:
        raise ValueError("replacement index batch contains rejected or conflicting rows; existing observations were preserved")
    return result, quarantine, pd.DataFrame(manifest)


def main():
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument("--master", default=str(MASTER))
    ap.add_argument("--manifest", default=str(MANIFEST)); ap.add_argument("--quarantine", default=str(QUARANTINE))
    ap.add_argument("--replace-observations", action="store_true",
                    help="replace existing DATE/INDEX rows present in this validated batch; abort if batch conflicts")
    ap.add_argument("files", nargs="+"); args = ap.parse_args()
    existing = pd.read_csv(args.master) if Path(args.master).exists() else None
    result, quarantine, manifest = import_index_files(args.files, existing, args.replace_observations)
    if args.replace_observations and not quarantine.empty:
        raise ValueError("replacement batch contains rejected or conflicting rows; existing index observations were preserved")
    Path(args.master).parent.mkdir(parents=True, exist_ok=True); result.to_csv(args.master, index=False)
    for target, new in ((args.manifest, manifest), (args.quarantine, quarantine)):
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        try:
            old = pd.read_csv(target) if Path(target).exists() else pd.DataFrame()
        except pd.errors.EmptyDataError:
            old = pd.DataFrame()
        pd.concat([old, new], ignore_index=True, sort=False).drop_duplicates().to_csv(target, index=False)
    print(f"Index observations: {len(result)}; quarantined: {len(quarantine)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
