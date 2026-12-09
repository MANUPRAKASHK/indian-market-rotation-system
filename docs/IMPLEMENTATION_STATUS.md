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


## Development integration and audit update — 2026-12-09

- Pull requests #2, #3 and #4 were merged into `integration/all-phases-dev` only. The default branch remains `main`; Phase 1 PR #1 remains open as a draft.
- Integrated development validation passed on run https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48337638598 after the latest Phase 4 comparability regression test.
- Added `scripts/audit_phase2_history.py`, tests, documentation and `.github/workflows/phase2-security-history-audit.yml`. The workflow downloads the actual Phase 2 multi-year artifact from run 48327887247, audits it, and uploads separate CSV/JSON reports.
- Initial full-artifact audit passed on run https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48337305276. Results: 2,040,539 daily rows; 446,546 weekly rows; 723 archive sessions from 2024-01-02 to 2026-12-09; 5,804 exact symbol+series histories; 4,071 distinct source ISINs; zero blank ISIN rows, duplicate daily keys or invalid OHLCV rows; 247 symbol+series histories contain more than one ISIN; 2,351 histories have below 90% observation coverage.
- Important interpretation: observation coverage is NOT proof of missing data. An absent symbol row can mean no trade, suspension, or a security-specific absence. Low observation coverage must not automatically exclude thinly traded Main Board or SME securities. The report labels were updated to use `OBSERVATION_COVERAGE_PCT` and `ABSENT_ARCHIVE_SESSIONS` for clarity; the renamed report is being rerun.
- Multiple ISINs within one symbol+series are identity-review cases, not records to merge. Corporate-action history and dated official symbol/ISIN crosswalks remain necessary before adjusted-price technical signals can be trusted.
- Phase 4 now prevents YoY growth comparisons across different statement bases or currency units. The latest integrated test run passed after this change.

## Still outstanding

1. Complete Phase 2 review of the 247 multi-ISIN histories against official dated identity/corporate-action evidence; populate dated index membership ADD/REMOVE events; build verified split/bonus adjustment factors and separate dividend total-return treatment.
2. Expand Phase 3 beyond broad base/contraction heuristics to successive VCP-style contractions, flags and cup-with-handle candidates; then validate full-universe outputs with raw-price and corporate-action warnings.
3. Build free official-source Phase 4 filing importers and load verified financial records; add sector-aware financial scoring and multi-year trend metrics.
4. Integrate Phase 1–4 outputs into the dashboard, including technical/fundamental intersection, independent RS sorting, period controls, data freshness and CSV/Excel exports.
5. Test the Pages deployment fix on the development branch and complete end-to-end acceptance before any production release.


## Latest verification addendum — 2026-12-09

- The integrated suite now passes **86 tests**, and all 23 Python script modules compile: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48338905857.
- Phase 3 adds weekly VCP-style three-contraction, flag/pause and cup-with-handle candidate heuristics with transparent measurements and synthetic fixtures. The initial new cup/handle fixture had inconsistent array lengths; it was corrected, and the integrated suite subsequently passed. These are heuristic candidates only, not visually confirmed patterns.
- Phase 4 comparison logic now isolates ISIN/period histories by board, statement basis and currency unit. Consolidated/standalone and INR crore/lakh periods are not compared across one another.
- The updated Phase 2 artifact audit including the observed ISIN-transition review output passed: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48338897190. It still finds 247 symbol+series histories with multiple ISINs (502 per-ISIN observation rows). The new `symbol_isin_transition_observations.csv` provides each ISIN's first/last observed dates and row count, explicitly marked as requiring official effective-date verification; it does not infer effective dates.
- Observation coverage below 90% affects 2,351 symbol+series histories. This is an observation-density indicator only. No security is automatically removed; absent rows can reflect no trade, suspension or other security-specific conditions.
- Audit report artifact: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48338897190/artifacts/16302414032.
