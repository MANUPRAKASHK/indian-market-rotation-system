#!/usr/bin/env python3
"""Validate time-aware NSE index constituent snapshots without inventing dates."""
from __future__ import annotations

import argparse
import csv
import re
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SNAPSHOTS = ROOT / "data/reference/index_constituent_snapshots.csv"
DEFAULT_MASTER = ROOT / "data/reference/unified_stock_master.csv"
REQUIRED = {
    "snapshot_id", "index_name", "index_type", "company_name", "industry",
    "symbol", "series", "isin", "observed_at", "as_of_date",
    "effective_from", "effective_to", "membership_status", "source_type",
    "source_reference",
}
ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


def _valid_date(value: str, field: str, row_number: int) -> None:
    if value:
        try:
            if field == "observed_at":
                datetime.fromisoformat(value.replace("Z", "+00:00"))
            else:
                date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"row {row_number}: invalid {field} date {value!r}") from exc


def validate_rows(rows: list[dict[str, str]]) -> dict[str, int]:
    seen: set[tuple[str, str, str]] = set()
    index_members: dict[str, set[str]] = {}
    for row_number, row in enumerate(rows, start=2):
        missing = REQUIRED - set(row)
        if missing:
            raise ValueError(f"row {row_number}: missing columns {sorted(missing)}")
        for field in ("snapshot_id", "index_name", "symbol", "series", "isin", "observed_at"):
            if not row[field].strip():
                raise ValueError(f"row {row_number}: {field} cannot be blank")
        isin = row["isin"].strip().upper()
        if not ISIN_RE.fullmatch(isin):
            raise ValueError(f"row {row_number}: invalid ISIN format {isin!r}")
        if row["index_type"] not in {"SECTOR", "INDUSTRY", "THEMATIC"}:
            raise ValueError(f"row {row_number}: unsupported index_type {row['index_type']!r}")
        for field in ("observed_at", "as_of_date", "effective_from", "effective_to"):
            _valid_date(row[field], field, row_number)
        if row["effective_from"] and row["effective_to"]:
            if row["effective_from"] > row["effective_to"]:
                raise ValueError(f"row {row_number}: effective_from is after effective_to")
        key = (row["snapshot_id"], row["index_name"], isin)
        if key in seen:
            raise ValueError(f"row {row_number}: duplicate snapshot/index/ISIN {key}")
        seen.add(key)
        index_members.setdefault(isin, set()).add(row["index_name"])
        if row["membership_status"] == "SNAPSHOT_DATE_UNKNOWN" and row["as_of_date"]:
            raise ValueError(
                f"row {row_number}: unknown-date snapshot must not claim an as_of_date"
            )
    return {
        "rows": len(rows),
        "snapshots": len({r["snapshot_id"] for r in rows}),
        "indices": len({r["index_name"] for r in rows}),
        "securities": len(index_members),
        "multi_index_securities": sum(len(v) > 1 for v in index_members.values()),
    }


def load_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"{path}: CSV has no header")
        missing = REQUIRED - set(reader.fieldnames)
        if missing:
            raise ValueError(f"{path}: missing columns {sorted(missing)}")
        return list(reader)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshots", type=Path, default=DEFAULT_SNAPSHOTS)
    parser.add_argument("--stock-master", type=Path, default=DEFAULT_MASTER)
    args = parser.parse_args()
    stats = validate_rows(load_rows(args.snapshots))
    unmatched = 0
    if args.stock_master.exists():
        with args.stock_master.open(newline="", encoding="utf-8-sig") as handle:
            master_isins = {r["isin"].strip().upper() for r in csv.DictReader(handle) if r.get("isin")}
        snapshot_isins = {r["isin"].strip().upper() for r in load_rows(args.snapshots)}
        unmatched = len(snapshot_isins - master_isins)
    print("Index constituent snapshot validation: PASS")
    for key, value in stats.items():
        print(f"{key}: {value}")
    print(f"unmatched_stock_master_isins: {unmatched}")
    print("Note: unmatched ISINs are reported, not silently removed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
