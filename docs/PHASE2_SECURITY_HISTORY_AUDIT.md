# Phase 2 per-security history audit

This audit consumes the multi-year Phase 2 artifact after extraction. It produces:
- `security_history_coverage.csv`: one row per exact SYMBOL+SERIES history, with coverage measured against trading sessions present in the archive between that security's first and last observations.
- `isin_history_coverage.csv`: separate ISIN-keyed coverage/identity view; multiple symbols for one ISIN are flagged for review, never merged.
- `history_audit_summary.json`: overall row/session/identity/error totals.

The audit does not infer missing exchange sessions from weekdays, fill prices, resolve blank ISINs, or fuzzy-match names. A history below 90% coverage is a review flag, not an automatic exclusion. Blank ISINs and multiple ISINs for a symbol/series are explicitly reported. Raw prices remain unadjusted until verified corporate-action adjustment factors exist.

## Run locally

```bash
python scripts/audit_phase2_history.py \
  --daily data/phase2_history/daily_ohlcv.csv.gz \
  --weekly data/phase2_history/weekly_ohlcv.csv.gz \
  --out data/phase2_history_audit
```

## GitHub Actions

Run the `Phase 2 artifact security-history audit` workflow manually. Supply the successful backfill run ID (default: `48327887247`). It downloads the named artifact from that run, runs the audit, and uploads the CSV/JSON reports as a separate artifact. It does not modify production data or publish to the dashboard.
