# Phase 2 – Historical data expansion

Status: multi-year daily/weekly/index history backfill and validation passed on 2026-12-09. Corporate actions, historical membership and symbol/ISIN history remain outstanding; Phase 2 is not complete.
Branch: `phase2/historical-data-expansion`
Base: Phase 1 development branch. Production/default branch is unchanged.
Scope: NSE Main Board and SME; BSE remains deferred. Free official/public data only.

## Objectives

1. Expand daily equity history toward 2–3 years using NSE public bhavcopy archives.
2. Preserve OHLCV, previous close, turnover, trades and delivery fields where the source provides them.
3. Build weekly OHLCV from daily bars, using only completed weeks for downstream signals.
4. Expand daily index history to OHLC and 52-week fields from NSE PR archives.
5. Build per-security and per-index coverage/quality reports; never silently fill missing sessions.
6. Audit official corporate-action sources and establish a normalized, effective-date-aware event schema before adjusted prices are calculated.
7. Reconstruct historical index membership only from dated official evidence; current snapshots are not backdated.
8. Keep raw source archives, normalized datasets and Phase 1 outputs separate.

## Official data sources

See [Phase 2 official free data source register](PHASE2_OFFICIAL_DATA_SOURCES.md) for NSE bhavcopy, index PR archives, corporate actions, historical index membership and adjustment rules.

## Current Phase 2 implementation

- `scripts/phase2_history_backfill.py`: isolated NSE daily OHLCV/index OHLC ingestion, gzip outputs, weekly OHLCV aggregation, coverage and download log.
- `scripts/normalize_corporate_actions.py`: normalizes an NSE corporate-actions CSV export and preserves ambiguous rows in a manual-review file. It does not yet download the corporate-actions export automatically or calculate adjusted prices.\n- `scripts/historical_index_membership.py`: converts manually captured, verified official ADD/REMOVE events with explicit effective dates into date-bounded membership intervals; unresolved/unsupported events go to a review queue. It does not scrape notices or infer dates.\n- `scripts/dated_security_identity.py`: resolves blank historical ISINs only through an exact symbol+series crosswalk with official verification and valid-from/valid-to dates. It preserves source ISINs and flags conflicts rather than overwriting them.
- `tests/test_phase2_history_backfill.py`: weekly aggregation and incomplete-week tests.
- Pilot workflow: validates a short historical date range first. A successful pilot is required before attempting the full multi-year archive.

## Data definitions

Daily equity key: `DATE + SYMBOL + SERIES`; ISIN mapping is applied from the dated stock master as a separate join, not by fuzzy symbol matching.
Daily fields: PREV_CLOSE, OPEN, HIGH, LOW, CLOSE, VOLUME, TURNOVER_LACS, TRADES, DELIV_QTY, DELIV_PCT.
Weekly fields: first OPEN, maximum HIGH, minimum LOW, last CLOSE, summed volume/turnover/trades/delivery quantity, session count and first/last session.
Index daily fields: DATE, INDEX, PREV_CLOSE, OPEN, HIGH, LOW, CLOSE, HI_52_WK, LO_52_WK.

## Data integrity rules

- Do not interpolate or forward-fill missing prices or volumes.
- Reject duplicate date/symbol/series and invalid OHLC relationships.
- Keep unavailable archive dates in a download log.
- A week is not considered complete until its Friday session is observed. Holiday-shortened weeks require a future explicit trading-calendar check before relaxing this conservative rule.
- Corporate actions must have official source, ex-date/effective date, security identity and event terms. Do not compute adjusted prices from unverified event data.
- Historical constituent intervals require official effective dates. Current membership snapshots cannot be backdated.
- Preserve source files and provenance; generated datasets are rebuildable artifacts, not committed into Git.

## Acceptance gates

A. Pilot: historical dates are successfully retrieved and parsed for both bhavcopy and index PR; OHLCV fields are non-null/valid; weekly aggregation tests pass.
B. Coverage: target range is at least 2 years, with per-security start/end/session coverage and explicit gaps. 3 years is preferred if NSE archives permit.
C. Corporate actions: official free source audit completed; split/bonus/dividend events normalized; adjustment logic tested against known examples. If source coverage cannot be verified, raw prices remain primary and adjusted prices are marked unavailable.
D. Membership: official dated changes imported only where effective dates are explicit; unknown history remains unknown.
E. Reconciliation: daily/weekly OHLCV and index series validated, idempotent reruns confirmed, and artifacts produced by Actions.
F. Phase 2 completion report updated only after the acceptance gates are met.

## Not yet complete

This branch currently contains the pipeline foundation and a pilot test suite. No claim is made yet that NSE archives provide a continuous 2–3 years for every security, that corporate actions are fully sourced, or that historical index membership is complete.


## Multi-year history run — 2026-12-09

Workflow: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48327887247

The end-to-end download, validation and artifact upload completed successfully.

- Requested range: 2024-01-02 to 2026-12-09
- Available equity/index sessions: 723
- Equity rows: 2,040,539
- Distinct symbols: 4,018
- Index series: 140
- Index rows: 81,754
- Weekly equity rows: 446,546
- Unavailable requested dates: 44 (logged; not silently filled)
- Artifact: `phase2-multi-year-history`, 683,120,152 bytes, ID `16298257798`, retained until 2027-01-08.

This confirms a usable 2024–2026 historical base, not complete history for every security. Per-security gaps and ISIN availability still require review. The artifact is a workflow artifact, not committed to the repository.