# Implementation status — Phase 1 to Phase 5

Last checked: 2026-12-09 (GitHub Actions state)

This tracker distinguishes passing unit tests from end-to-end acceptance. A passing module test does not prove complete data coverage or production readiness.

## Phase 1 — Stock master and relative strength

Branch: `phase1/unified-stock-master`
Pull request: https://github.com/MANUPRAKASHK/indian-market-rotation-system/pull/1 (open draft; not merged)

Verified:
- Stock-master and RS/crossover test workflows passed on 2026-12-09.
- Official current constituent snapshot validation passed for the currently loaded source files.
- RS design uses Nifty 500 as primary benchmark, 5D/30D/60D/123D horizons, and date-valid verified secondary memberships.
- Weekly/monthly crossover scans are designed to use completed candles.

Outstanding:
- Review and acceptance of stock-master source coverage.
- End-to-end generated stock/RS CSVs and dashboard integration.
- Confirm all index-membership provenance and effective-date requirements.
- User review and approval before merge.

## Phase 2 — Historical data expansion

Branch: `phase2/historical-data-expansion`

Verified:
- Historical pilot workflows passed for short date ranges.
- Phase 2 unit tests passed in the full-history workflow before download began.
- Initial daily/weekly/index history pipeline and quality reporting exist.
- Corporate-action CSV normalizer exists; it does not yet create adjusted prices.

Current run:
- Multi-year backfill run: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48327887247
- Completed successfully on 2026-12-09: 723 sessions (2024-01-02 to 2026-12-09), 2,040,539 equity rows, 4,018 symbols, 140 index series, 81,754 index rows and 446,546 weekly equity rows.
- 44 requested dates were unavailable and are logged; do not treat the data as gap-free.
- Validation and artifact upload passed. Artifact ID 16298257798 (683,120,152 bytes; 30-day retention).

Outstanding:
- Confirm full run completion, validation report and artifact.
- Review actual coverage/gaps by security and index.
- Complete official corporate-action event handling and tested adjustment factors; keep dividend total-return separate.
- Build dated historical symbol/ISIN crosswalks; unresolved identity must remain unresolved.
- Build historical index membership intervals only from official dated notices/evidence. Current snapshots are not backdated.
- Confirm idempotent reruns and missing-session recovery.

## Phase 3 — Technical discovery

Branch: `phase3/technical-discovery`

Verified:
- Initial daily indicators and weekly EMA20 scan code exist.
- The first test workflow failed because the test runner could not import the `scripts` package; the workflow was corrected to set `PYTHONPATH: .`.
- Corrected workflow passed: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48330419377
- Added MA20/50/200 compression measurements and 26/52/78/104-week close-zone/wick-range base-contraction candidate scan.
- Added synthetic unit tests for 104-week base contraction and MA compression; latest workflow passed: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48332182055

Outstanding:
- Expand beyond the new base/contraction candidate scan to basic VCP-style successive contractions, flags and cup-with-handle heuristics.
- Ensure completed-bar/no-look-ahead and corporate-action safeguards across every scan.
- Add full-universe output generation, history-aware treatment and historical validation.
- Integrate with dashboard only after the data contracts are stable.

## Phase 4 — Fundamental research and scoring

Branch: `phase4/fundamental-scoring`

Verified:
- Initial CSV contract and transparent 100-point scoring engine exist.
- Missing values, coverage, source verification and ISIN identity safeguards are implemented.
- Initial unit tests passed: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48329998985
- Added mandatory `STATEMENT_BASIS` and `CURRENCY_UNIT` metadata and validation; latest six-test workflow passed: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48333578042.

Outstanding:
- Add source-specific free filing importers and load verified real company records; statement basis and unit metadata are now mandatory in the input contract.
- Load and validate actual company records; full-universe data is not yet present.
- Validate units, consolidated/standalone basis, period alignment and restatements.
- Add financial-sector and other sector-aware scoring.
- Add margins, multi-year growth, leverage/cash conversion trends and order-book/capex provenance.
- Keep fundamental score separate from technical score.

## Phase 5 — Platform integration, dashboard and deployment

Branch: `phase5/platform-integration` (created from Phase 4 branch)

Created:
- `docs/PHASE5_PLATFORM_INTEGRATION.md`: canonical data contracts, EOD orchestration, dashboard, exports, deployment and release gates.

Outstanding:
- Implement the integrated orchestration and shared output contracts.
- Build dashboard views for market regime, index/sector rotation, dual RS, crossovers, technical discovery, fundamentals and their intersection.
- Add Excel/CSV exports and visible data freshness/pipeline status.
- Add last-known-good publication, failure handling and end-to-end smoke tests.
- Complete release gates before deployment is called production-ready.

## Repository and release controls

- Main/default branch remains unchanged by these phase branches.
- Phase 1 PR #1 remains open as a draft.
- Do not merge stacked phase branches or publish a production release until the end-to-end acceptance gates pass and the user reviews the result.
- Keep the NSE-first, free-data-only, Main Board/SME-separated, ISIN-based rules.
- BSE, paid feeds, intraday data and automated order execution remain out of V1 scope.


## Additional production observation — 2026-12-09

The existing scheduled workflow on the default branch completed its daily data calculation and commit steps, but its dashboard deployment job failed in run https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48333016703. The log reports that `actions/upload-pages-artifact@v3` completed and created artifact ID 16299327820, but `actions/deploy-pages@v4` then reported that it found zero `github-pages` artifacts. The likely permission gap is that the workflow grants `pages: write` and `id-token: write` but not `actions: read`, which the deploy action may need to inspect the workflow artifact. A proposed `actions: read` permission was added only on `phase5/platform-integration`; it has not been tested by a Pages deployment. The default-branch workflow was not changed.
