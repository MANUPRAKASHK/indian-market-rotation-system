# NSE CM UDiFF EOD ingestion — V1

## Selected source
Use **CM-UDiFF Common Bhavcopy Final (ZIP)** from the official NSE All Reports page:
https://www.nseindia.com/all-reports

NSE marks the legacy CM Bhavcopy CSV and CM Common Bhavcopy as discontinued. This project uses the UDiFF final ZIP instead.

## V1 operating mode
- Free-data-first.
- Manually download the official report while validating source reliability and applicable terms.
- No automated NSE scraping or scheduled download is enabled.
- The original ZIP remains unchanged.
- Record the selected CSV member and SHA-256 digest in normalized records.
- Normalize cash-market OHLCV into Parquet.
- Flag invalid or duplicate records as REVIEW; do not silently repair them.
- Missing optional fields remain null and receive explicit data statuses.

## Run
```bash
pip install -r requirements.txt
python scripts/normalize_nse_eod.py path/to/BhavCopy_NSE_CM_..._F_0000.csv.zip
pytest -q
```
Default output: `data/processed/nse_cm_eod.parquet`.

## Required fields
Trade date, symbol, series, open, high, low, close and traded volume. ISIN, previous close, turnover, trade count and VWAP are retained when present.

## Validation before production
Run against at least five actual NSE downloads from different dates. Reconcile source/output row counts and sample OHLCV values; investigate all REVIEW records and parser failures.

## Later stages
SME Bhavcopy requires separate schema testing. Index values, BSE-exclusive securities, corporate-action adjustments, DuckDB history, mapping and dashboards are later steps.

Public visibility does not itself establish permission for automated retrieval, storage or redistribution. Review applicable NSE terms before automation.
