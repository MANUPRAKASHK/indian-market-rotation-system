# First Working Build — EOD Data Foundation

## Scope of this first step

Build the smallest useful data foundation before expanding taxonomy, sector mapping or scoring.

1. Start with NSE cash-market daily EOD files.
2. Use the official UDiFF Common Bhavcopy as the preferred stock-level input where available.
3. Keep SME EOD data as a separate input until its layout is independently verified.
4. Accept manually downloaded CSV/ZIP files first. This avoids assuming that a public web page permits unattended scraping.
5. Normalize records into a consistent OHLCV schema and Parquet output.
6. Retain the original downloaded file unchanged and record its retrieval date/source separately.

## Official NSE report choices

The NSE All Reports page currently exposes:
- CM-UDiFF Common Bhavcopy Final (ZIP).
- Full Bhavcopy and Security Deliverable data.
- CM-MII Security File (listed securities).
- CM-MII Security File (NSE-listed and BSE-exclusive securities).
- SME Bhavcopy.
- Index reports and 52-week high/low reports.

The older CM Bhavcopy CSV and CM Common Bhavcopy are marked discontinued from 8 July 2024; use the UDiFF replacement instead. See [NSE All Reports](https://www.nseindia.com/all-reports).

## First-stage command

After downloading a permitted NSE UDiFF ZIP or supported CSV:

```bash
python scripts/normalize_nse_eod.py path/to/downloaded_bhavcopy.zip --out data/processed/nse_eod.parquet
```

The script:
- Reads a CSV or the largest CSV member in a ZIP.
- Maps known NSE header variants into standard field names.
- Validates dates, identity, OHLC relationships and volume.
- Removes duplicate date/symbol/series rows.
- Flags invalid rows as REVIEW; it does not silently repair them.
- Leaves missing values missing rather than converting them to zero.

## Important limitations in this first build

- This is a local-file normalizer, not yet an automated downloader.
- NSE report-page automation is not enabled until access terms and permitted retrieval method are confirmed.
- The parser must be tested against actual downloaded files from the current report format before it is treated as production-ready.
- Index-value ingestion, BSE, SME-specific normalization, corporate-action adjustment, point-in-time constituents and stock-to-industry mapping are subsequent steps.
- The initial normalized file is not yet a complete long-term database. DuckDB ingestion and daily partitioning will follow after sample-file validation.

## Acceptance checks before automation

1. Test against at least five different trading dates.
2. Confirm row counts against source files.
3. Check representative liquid, illiquid, SME and corporate-action cases.
4. Confirm no duplicate instrument/date records.
5. Compare OHLC and volume fields with the original report.
6. Record file publication delay, missing dates and parser failures.
