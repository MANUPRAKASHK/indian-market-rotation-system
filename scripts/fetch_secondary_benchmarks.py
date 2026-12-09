#!/usr/bin/env python3
"""Fetch official NSE Indices constituent CSV snapshots without inventing effective dates.

The published CSV is stored as an observed snapshot. It is deliberately NOT
promoted into the active dual-RS mapping until its effective/as-of date has
been independently established.
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data/reference/index_constituent_snapshots.csv"
FIELDS = [
    "snapshot_id", "index_name", "index_type", "company_name", "industry",
    "symbol", "series", "isin", "observed_at", "as_of_date",
    "effective_from", "effective_to", "membership_status", "source_type",
    "source_reference",
]
ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
INDEX_SOURCES = {
    "Nifty Chemicals": {
        "index_type": "SECTOR",
        "url": "https://www.niftyindices.com/IndexConstituent/ind_niftyChemicals_list.csv",
    },
    "Nifty India Defence": {
        "index_type": "THEMATIC",
        "url": "https://www.niftyindices.com/IndexConstituent/ind_niftyindiadefence_list.csv",
    },
}
ALIASES = {
    "company_name": ("company name", "companyname", "name"),
    "industry": ("industry",),
    "symbol": ("symbol", "ticker"),
    "series": ("series",),
    "isin": ("isin code", "isin", "isin_code"),
}


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.strip().lower()).strip()


def parse_constituents(csv_text: str, index_name: str, index_type: str,
                       source_url: str, observed_at: str,
                       as_of_date: str = "") -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValueError(f"{index_name}: source CSV has no header")
    headers = {_key(h): h for h in reader.fieldnames if h}
    selected: dict[str, str] = {}
    for field, aliases in ALIASES.items():
        match = next((headers[_key(alias)] for alias in aliases if _key(alias) in headers), None)
        if match is None:
            raise ValueError(
                f"{index_name}: cannot identify {field}; source headers={reader.fieldnames}"
            )
        selected[field] = match

    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    snapshot_id = re.sub(r"[^A-Z0-9]+", "_", index_name.upper()).strip("_") + "_" + observed_at[:10].replace("-", "")
    for line, source_row in enumerate(reader, start=2):
        value = lambda field: (source_row.get(selected[field]) or "").strip()
        isin = value("isin").upper()
        if not isin:
            continue
        if not ISIN_RE.fullmatch(isin):
            raise ValueError(f"{index_name}: invalid ISIN at CSV row {line}: {isin!r}")
        if isin in seen:
            raise ValueError(f"{index_name}: duplicate ISIN in source CSV: {isin}")
        seen.add(isin)
        rows.append({
            "snapshot_id": snapshot_id,
            "index_name": index_name,
            "index_type": index_type,
            "company_name": value("company_name"),
            "industry": value("industry"),
            "symbol": value("symbol").upper(),
            "series": value("series").upper(),
            "isin": isin,
            "observed_at": observed_at[:10],
            "as_of_date": as_of_date,
            "effective_from": "",
            "effective_to": "",
            "membership_status": "SNAPSHOT_DATE_UNKNOWN" if not as_of_date else "SNAPSHOT_DATE_RECORDED",
            "source_type": "official_nse_indices_csv",
            "source_reference": source_url,
        })
    if not rows:
        raise ValueError(f"{index_name}: source CSV yielded no valid constituent rows")
    return rows


def fetch_csv(url: str) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; IndianStockDiscoveryPlatform/1.0)",
            "Accept": "text/csv,text/plain,*/*",
            "Referer": "https://www.niftyindices.com/",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = response.read()
    return payload.decode("utf-8-sig")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--as-of-date", default="",
                        help="Only provide this when the official source explicitly states the constituent effective/as-of date (YYYY-MM-DD).")
    parser.add_argument("--indices", nargs="*", choices=sorted(INDEX_SOURCES),
                        default=sorted(INDEX_SOURCES))
    args = parser.parse_args()
    if args.as_of_date:
        datetime.strptime(args.as_of_date, "%Y-%m-%d")

    observed_at = datetime.now(timezone.utc).date().isoformat()
    fetched: list[dict[str, str]] = []
    for name in args.indices:
        source = INDEX_SOURCES[name]
        print(f"Fetching {name}: {source['url']}")
        text = fetch_csv(source["url"])
        rows = parse_constituents(
            text, name, source["index_type"], source["url"], observed_at, args.as_of_date
        )
        fetched.extend(rows)
        print(f"  constituents parsed: {len(rows)}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, str]] = []
    if args.output.exists():
        with args.output.open(newline="", encoding="utf-8-sig") as handle:
            existing = list(csv.DictReader(handle))
    existing_keys = {(r["snapshot_id"], r["index_name"], r["isin"]) for r in existing}
    additions = [
        row for row in fetched
        if (row["snapshot_id"], row["index_name"], row["isin"]) not in existing_keys
    ]
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(existing)
        writer.writerows(additions)
    print(f"New snapshot rows: {len(additions)}; total rows: {len(existing) + len(additions)}")
    print("Safety: rows remain snapshots; effective_from/effective_to are blank.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
