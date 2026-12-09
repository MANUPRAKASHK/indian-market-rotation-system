# Official secondary benchmark snapshot importer

Run:

```bash
python scripts/fetch_secondary_benchmarks.py
```

The importer retrieves the published constituent CSV files for:
- Nifty Chemicals (sector)
- Nifty India Defence (thematic)

Official source URLs are embedded in the script and point to NSE Indices' Index Constituent downloads. The script records the retrieval date in `observed_at`, the source URL, index type, symbol, series and ISIN. It appends new rows to `data/reference/index_constituent_snapshots.csv` and does not replace earlier snapshots.

## Important date and activation rule

The date the file was downloaded is NOT the membership effective date. Unless the official source explicitly supplies an as-of/effective date, `as_of_date`, `effective_from` and `effective_to` remain blank and the row is marked `SNAPSHOT_DATE_UNKNOWN`.

Even when an as-of date is supplied, this importer leaves `effective_from` blank. A dated snapshot proves membership on that date; it does not establish when membership began. Do not copy these rows into `secondary_benchmark_mapping.csv` as `VERIFIED_OFFICIAL` until the effective membership interval has been independently verified from official index-change notices or equivalent dated records.

This is intentional: the dual-RS engine must not treat a download timestamp as proof of membership on earlier dates. Historical membership reconstruction remains Phase 2 work.

## Current coverage

The first implementation fetches the two indices already represented by user-provided snapshots. Additional relevant NSE sectoral, industry and thematic indices can be added to `INDEX_SOURCES` after their official constituent download URLs are checked.
