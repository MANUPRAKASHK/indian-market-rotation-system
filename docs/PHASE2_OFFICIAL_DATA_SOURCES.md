# Phase 2 official free data source register

Reviewed: 2026-12-09. This is a source register, not a claim that every source has complete historical coverage.

## 1. Daily equity OHLCV

Primary source: NSE public UDiFF CM bhavcopy archive.

URL pattern:
`https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip`

The Phase 2 pilot successfully retrieved 2–12 January 2024 from this archive. The file contains date, symbol, series, ISIN, OHLC, volume, turnover and trade count; delivery fields are not supplied in the UDiFF format.

Legacy archive fallback for pre-UDiFF dates:
`https://nsearchives.nseindia.com/content/historical/EQUITIES/YYYY/MON/cmDDMONYYYYbhav.csv.zip`

Full bhavcopy with delivery data:
`https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv`

The full bhavcopy may not carry ISIN. Never join historical rows on symbol alone when symbols can change or be reused. Keep source ISIN where present; otherwise use a dated symbol/series identity crosswalk and mark unresolved rows.

## 2. Daily index OHLC

Primary source: NSE PR daily archive:
`https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/PRDDMMYY.zip`

The `pd*.csv` member contains market-index OHLC and 52-week high/low fields. Phase 2 reads all rows marked as market indices rather than only a hard-coded subset. Index volume is not assumed to exist.

## 3. Corporate actions

Official NSE corporate-actions search/download page:
https://www.nseindia.in/companies-listing/corporate-filings-actions

The page supports custom date filters and CSV download. Its visible columns include symbol, company, series, purpose, face value, ex-date, record date and book-closure dates. The source must be captured with the downloaded CSV and retrieval metadata. Normalization must preserve the raw purpose string and source row.

Required normalized fields:
- exchange, symbol, series, ISIN (when available), company_name
- action_type, purpose_raw, ex_date, record_date
- ratio_numerator, ratio_denominator, cash_amount
- face_value_from, face_value_to, source_url, retrieved_at, source_file

Adjustment policy:
- Split/bonus factors are derived only from explicit verified terms and the ex-date.
- Dividend-adjusted total-return series must be separate from split/bonus-adjusted price series.
- Rights, demergers, mergers, buybacks and capital reductions need event-specific treatment; do not apply a generic split factor.
- Missing/ambiguous action terms remain in a review queue; never infer an adjustment from a price gap alone.

## 4. Historical index membership

Official NSE Indices press releases:
https://www.niftyindices.com/press-release

Official reconstitution schedule:
https://www.niftyindices.com/resources/index-rebalancing-schedule

Press releases can specify inclusions, exclusions and the effective date. The rebalancing schedule describes review cadence, not the actual constituent list. Therefore:
- Import membership events only from dated notices or other official dated constituent snapshots.
- Record announcement date separately from effective date.
- Create interval rows with effective_from/effective_to only when the notice supports the exact dates.
- A review calendar, index launch date or current constituent list is not proof of historical membership.
- Retain original notice URL and extracted text for audit.

## 5. Source quality and limitations

- Free/public sources only; no broker API or paid data subscription.
- NSE archive availability is date-dependent; 404/blocked dates are logged, not silently filled.
- Historical equity data starts with the UDiFF pilot at 2024-01-02. The multi-year workflow will determine actual coverage through the current end date.
- If historical source gaps remain, publish per-security coverage and gap reports. Do not state that all listed securities have a continuous history.
- BSE remains deferred.
