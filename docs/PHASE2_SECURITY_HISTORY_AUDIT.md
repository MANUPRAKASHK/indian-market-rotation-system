# Phase 2 per-security history audit

This audit consumes the multi-year Phase 2 artifact after extraction. It produces:
- `security_history_coverage.csv`: one row per exact SYMBOL+SERIES history, with observation coverage measured against all archive sessions between that security's first and last observations. An absent symbol row is not proof of a missing source file: it may reflect no trade, suspension, or another security-specific condition.
- `isin_history_coverage.csv`: separate ISIN-keyed coverage/identity view; multiple symbols for one ISIN are flagged for review, never merged.
- `history_audit_summary.json`: overall row/session/identity/error totals.

The audit does not infer missing exchange sessions from weekdays, fill prices, resolve blank ISINs, or fuzzy-match names. Observation below 90% is a review flag only, not proof of missing data and never an automatic exclusion. Thinly traded SME and trade-to-trade securities can naturally have sparse rows. Blank ISINs and multiple ISINs for a symbol/series are explicitly reported. Raw prices remain unadjusted until verified corporate-action adjustment factors exist.

## Run locally

```bash
python scripts/audit_phase2_history.py \
  --daily data/phase2_history/daily_ohlcv.csv.gz \
  --weekly data/phase2_history/weekly_ohlcv.csv.gz \
  --out data/phase2_history_audit
```

## GitHub Actions

Run the `Phase 2 artifact security-history audit` workflow manually. Supply the successful backfill run ID (default: `48327887247`). It downloads the named artifact from that run, runs the audit, and uploads the CSV/JSON reports as a separate artifact. It does not modify production data or publish to the dashboard.
