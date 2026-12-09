# Phase 1 completion status

Last reviewed: 2026-12-09
Working branch: `phase1/unified-stock-master`
Production/default branch: unchanged
Exchange scope: NSE Main Board + NSE SME. BSE is explicitly deferred to a later phase.

## Implemented and verified foundations

- Unified NSE stock master builder uses ISIN as security identity and keeps Main Board and SME separate.
- User-provided NSE master snapshot is available in the ChatGPT Library: 3,228 securities (2,644 Main Board; 584 SME), 3,228 unique ISINs. It has not yet been committed to this public repository.
- Daily NSE Bhav Copy backfill captured 150 sessions from 2026-05-04 through 2026-12-08: 492,529 price rows across EQ, BE, BZ, SM, ST and SZ series.
- The same backfill captured 73 index price series for all 150 sessions, including Nifty 500 and a range of sectoral/thematic indices.
- Nifty 500 stock RS calculator supports 5D, 30D, 60D and 123D excess-return windows on aligned sessions.
- Dual RS calculator supports Nifty 500 plus one verified, date-effective secondary index. Unverified/undated memberships are not activated.
- The index catalogue is maintained in `data/reference/index_universe.csv`; the detailed registry `data/reference/index_registry.csv` has now been expanded to all 170 catalogue rows. Each row is `CATALOGUE_ONLY` until its constituent source, index identity and data coverage are validated.
- Official NSE constituent snapshots have been fetched for Nifty Chemicals and Nifty India Defence (42 rows total, 0 unmatched ISINs). These are observed snapshots, not effective-dated historical membership.
- Weekly/monthly RS zero-line scanner is implemented with the newest incomplete resampled bucket excluded.
- Stock discovery dashboard page includes period selection, separate RS sorting, segment filter, search, and weekly/monthly crossover views.

## Data validation observed

Using the NSE stock master snapshot and the 150-session backfill:
- 3,223 of 3,228 master securities have at least one matching price series in the backfill.
- Current aligned price coverage for Nifty 500 RS: 2,994 securities at 5D, 2,791 at 30D, 2,555 at 60D and 2,315 at 123D.
- 73 index price series are available in the backfill for 150 sessions.
- No secondary mapping is currently active because the two constituent snapshots do not establish the official effective date required by the current activation gate.
- The dashboard's required output CSVs (`data/stock_dual_rs.csv` and `data/rs_zero_crossovers.csv`) have not yet been generated and published by an integrated workflow.

## Remaining acceptance requirements

1. Build and validate constituent-source discovery/import for the full relevant NSE sectoral, industry and thematic equity universe. Do not treat the 170-row catalogue as proof that all 170 indices have usable constituent data. The 170 rows include broad-market and strategy entries as well.
2. Establish source-dated current membership and, where available, effective-dated membership history. A current snapshot must not be backdated to an index launch date or treated as proof of historical membership.
3. Generate real `stock_dual_rs.csv` and `rs_zero_crossovers.csv` from the approved 3,228-row NSE master and historical price data; validate outputs, coverage, statuses, aligned dates and representative securities.
4. Add an integrated, repeatable workflow to build/publish those output CSVs and connect the dashboard to the generated outputs. Validate the dashboard against real outputs.
5. Re-run the full Phase 1 acceptance checklist and confirm that unavailable secondary mappings are clearly labelled rather than fabricated.

## Scope and safety rules

- BSE is deferred and is not a Phase 1 blocker.
- NSE Main Board and SME are separate segments; keep all supported equity series and preserve ISIN identity.
- Nifty 500 remains the primary stock RS benchmark. Secondary RS uses the relevant verified sector/industry/thematic index, with multiple memberships retained and one eligible primary display association.
- Do not mark an index RS-ready unless constituent membership and usable free daily index-price history are both verified.
- Do not infer historical membership from an index launch date or an undated snapshot.
- Missing/insufficient data remains blank with an explicit status; never substitute zero.
- Keep development on the isolated Phase 1 branch until validation is complete and the user explicitly approves merging.
