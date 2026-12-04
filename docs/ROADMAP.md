# Development Roadmap

## Stage 0 — Foundation
- [x] Create dedicated private repository.
- [ ] Add project scope, methodology and data governance.
- [ ] Agree on data-source access and permitted use.
- [ ] Finalise instrument identifiers and master-data model.

## Stage 1 — Data foundation
- [ ] Build index, security, industry and constituent masters.
- [ ] Implement approved EOD ingestion adapter.
- [ ] Validate corporate-action treatment and history coverage.
- [ ] Store immutable source snapshots and derived data in DuckDB/Parquet.
- [ ] Add data-quality and run-status reports.

## Stage 2 — Analytics
- [ ] Broad-market and market-cap regime measures.
- [ ] RS and multi-horizon momentum.
- [ ] Index/sector breadth.
- [ ] Consolidation and volatility measures.
- [ ] Industry aggregation and overlap controls.
- [ ] Stock ranking, confidence and risk flags.

## Stage 3 — Reporting and automation
- [ ] Excel dashboard export.
- [ ] Daily EOD workflow after source approval.
- [ ] Weekly structural report.
- [ ] Retry, missed-run recovery and duplicate protection.
- [ ] Historical snapshot archive.

## Stage 4 — Validation
- [ ] Backtest across multiple market regimes.
- [ ] Measure turnover, lag, false positives and drawdowns of research cohorts.
- [ ] Review survivorship and look-ahead bias.
- [ ] Calibrate thresholds and weights with a versioned change log.

## Stage 5 — Expansion
- [ ] Expand custom industry baskets (aerospace/space technology, railways, nuclear power, automation, data centres, etc.).
- [ ] Add further sector themes only with documented membership rules.
