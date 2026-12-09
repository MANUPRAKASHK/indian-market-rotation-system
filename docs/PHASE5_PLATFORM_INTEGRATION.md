# Phase 5 — Platform integration, dashboard and deployment

## Objective

Turn the Phase 1–4 research modules into one repeatable, auditable NSE end-of-day research platform. Phase 5 consumes the validated outputs of earlier phases; it must not conceal missing data or bypass their quality gates.

## Fixed project constraints

- Free data and free-tier tooling only; no paid market-data subscription.
- NSE universe initially. BSE remains deferred.
- Main Board and SME remain separate categories.
- ISIN is the security identity. Never fuzzy-merge securities by symbol or company name.
- Nifty 500 is the primary stock RS benchmark. Secondary sector/industry/theme benchmarks require verified, date-valid membership.
- RS horizons: 5D, 30D, 60D and 123D; weekly and monthly zero-line crossovers use completed candles only.
- Preserve source provenance, data status, timestamps, calculation version and methodology version.
- No automated order execution or buy/sell claims.

## Integration sequence

### 5.1 Canonical data contracts
- Security master: ISIN, exchange, symbol, board/segment, company name, active dates and source provenance.
- Daily/weekly OHLCV: ISIN/security key, session date, OHLCV, source, adjustment status and validation status.
- Index prices and constituent membership: index identifier, observation date, effective-from/effective-to dates and official source.
- RS output: ISIN, board, benchmark identifier, horizon, stock return, benchmark return, RS percentage-point value, calculation date and availability status.
- Technical output: ISIN, calculation date, indicator/pattern fields, completed-bar flag, raw/adjusted-price status and confidence/limitations.
- Fundamental output: ISIN, reporting period, consolidated/standalone basis, units, reported date, source URL, verification status, individual metric scores, coverage and total score.
- Every dataset must have a documented schema and deterministic key.

### 5.2 Daily EOD orchestration
1. Acquire official/free NSE EOD source files.
2. Preserve raw source files and checksums.
3. Normalize and validate data.
4. Update historical price and index stores.
5. Recalculate RS and completed-candle crossover scans.
6. Recalculate technical discovery candidates.
7. Refresh fundamentals only when new verified filings are available; do not fabricate daily fundamental updates.
8. Produce output snapshots and a run manifest.
9. Run data-quality and output-contract checks.
10. Publish only when required gates pass; otherwise retain the last good dashboard and show the failed run status.

### 5.3 Dashboard
The dashboard should provide separate, linked views:
- Market regime and Nifty 500 context.
- Index/sector/theme rotation and breadth.
- Stock RS vs Nifty 500 with 5D/30D/60D/123D selector and independent sortable columns.
- Secondary benchmark RS with the actual benchmark name or explicit unavailable status.
- Weekly/monthly RS zero-line crossover lists.
- Technical discovery: early-stage candidates, breakout proximity, pullbacks, MA compression, long bases and VCP/flag/cup-handle candidates.
- Fundamental research: score, coverage, reporting period, source verification and missing-data flags.
- Combined intersection view, while keeping technical and fundamental scores separate.
- Main Board and SME filters remain distinct.
- Visible as-of date, data freshness, history depth and pipeline status.

### 5.4 Excel and research exports
- Generate downloadable CSV/XLSX snapshots for stock RS, index/sector rotation, technical candidates, fundamental scores and combined intersection.
- Include methodology, data dictionary, source provenance and run timestamp.
- Do not treat an export as current if its run failed or its source data is stale.

### 5.5 Deployment and operations
- Static dashboard deployment through GitHub Pages / GitHub Actions where supported by the existing repository setup.
- Keep secrets out of source control and public artifacts.
- Use least-privilege workflow permissions.
- Add retry/backoff, duplicate-run protection, missed-session recovery and immutable run manifests.
- Preserve last-known-good published outputs when an update fails.
- Add a visible pipeline health/status section.
- No paid hosting, APIs, databases or software subscriptions in V1.

## Release gates

Phase 5 is not production-ready until all of the following are demonstrated:
1. Phase 1–4 branches are reviewed and their tests pass.
2. Phase 2 full-history run has completed, artifacts are available, and coverage/quality report is reviewed.
3. Corporate actions and raw-vs-adjusted price treatment are explicit; unsafe/unverified series are flagged and excluded from affected technical comparisons.
4. Index constituent membership has official effective dates; snapshots alone are not backdated.
5. RS outputs reconcile against independently calculated sample cases for every horizon.
6. Technical indicators use completed bars and avoid look-ahead bias.
7. Fundamental calculations preserve period basis, units, source provenance and missing-data status.
8. Dashboard and exports show the same as-of snapshot and calculation version.
9. A failed or stale run cannot silently overwrite the last good publication.
10. A full end-to-end dry run and acceptance checklist pass.

## Explicit non-goals for V1

- Intraday data.
- Paid feeds or paid subscriptions.
- BSE universe until separately approved.
- Automated trading, broker integration or order placement.
- AI-generated financial facts without cited/verified source records.
- Automatic classification or index membership guesses where official evidence is absent.

## Current status

This branch establishes the Phase 5 integration contract. Implementation is gated on validated Phase 1–4 outputs; do not mark deployment complete merely because a static page or workflow exists.
