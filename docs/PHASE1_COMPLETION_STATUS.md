# Phase 1 completion status

Last validated: 2026-12-09
Working branch: `phase1/unified-stock-master`
Production/default branch: unchanged; no merge or deployment performed.
Exchange scope: NSE Main Board + NSE SME. BSE is explicitly deferred.

## Phase 1 result

**Development-branch acceptance build passed.** The integrated GitHub Actions run generated the stock master, current constituent snapshots, secondary mapping file, dual-RS dataset and weekly/monthly crossover dataset. It validated the datasets and published them to this branch.

- Integrated build: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48326249617
- Published data commit: `ed6442ed10f25592d5571cdf4fcc8ad27278ceda`
- Build artifact: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48325791692

## Work packages 1–5

### 1. NSE index universe and constituent-source audit

- Index catalogue: 170 rows in `data/reference/index_universe.csv`; detailed registry expanded to 170 rows.
- Constituent-source discovery covers the 85 NSE sectoral and thematic equity indices.
- 34 of 85 currently have publicly accessible official NSE Indices constituent CSVs matching the discovery patterns.
- 51 of 85 returned `NOT_FOUND` for the tested public static-file patterns. This is not a claim that they are paid-only; it means no matching public URL was found by this importer.
- Current snapshot import generated 1,137 constituent rows across 34 indices.
- 254 ISINs have membership in more than one imported index.
- 11 constituent ISINs did not match the NSE stock master and are reported by validation; no symbol-based identity substitution is performed.
- Current snapshots are date-stamped observations. They are not treated as historical membership intervals.

Files:
- `data/reference/index_registry.csv`
- `data/reference/index_constituent_source_audit.csv`
- `data/reference/index_constituent_snapshots_current.csv`
- `data/reference/secondary_benchmark_mapping.csv`

### 2. Dual relative strength

- 3,228 NSE securities: 2,644 Main Board and 584 SME.
- ISIN is the primary identity; Main Board and SME remain separate.
- 151 trading sessions from 2026-05-04 through 2026-12-09.
- 496,002 Bhav Copy rows across EQ, BE, BZ, SM, ST and SZ.
- 73 index price series.
- Nifty 500 RS coverage:
  - 5D: 3,195 securities
  - 30D: 3,071
  - 60D: 2,814
  - 123D: 2,073
- Secondary RS current-snapshot coverage:
  - 350 securities have a usable secondary index price series.
  - Secondary RS coverage: 5D 349; 30D 338; 60D 293; 123D 248.
  - 281 have a constituent mapping but the corresponding index price history is unavailable under the verified name/alias set.
  - 2,597 have no imported secondary constituent mapping.
- Secondary RS values use common aligned sessions. Unavailable values remain blank with a status; they are not replaced with zero.
- Multiple memberships are retained. The current display selects one eligible primary association, with sector/industry ahead of thematic as the current default priority.

Important membership boundary:
- Current official snapshots activate secondary RS for the snapshot date only.
- They are not backdated to index launch dates or earlier periods.
- Historical secondary weekly/monthly crossovers remain unavailable until effective-dated membership history is sourced.

### 3. Weekly and monthly crossover scans

- 6,456 records: one weekly and one monthly record per NSE security.
- Only completed weekly/monthly candles are used; the newest incomplete resampled bucket is excluded.
- Signals are calculated against Nifty 500 because current constituent snapshots do not establish historical secondary membership.
- Results in the validated build:
  - Bullish zero cross: 1,231
  - Bearish zero cross: 1,415
  - No crossover: 3,664
  - Insufficient completed candles: 146

### 4. Dashboard integration

- `dashboard/stock-discovery.html` loads `data/stock_dual_rs.csv` and `data/rs_zero_crossovers.csv` from this development branch.
- Includes the 5D/30D/60D/123D selector, independent sorting for Nifty 500 and secondary RS, Main Board/SME filtering, search, and weekly/monthly crossover views.
- The integrated workflow verifies the expected output files and columns, plus the dashboard's CSV paths, lookback selectors, segment/search controls, independent sort controls, and weekly/monthly selectors.
- The workflow is configured for a weekday 17:00 IST refresh and manual dispatch. GitHub scheduled workflows run from the default branch, so automatic scheduled refresh becomes active after this workflow is merged to the default branch; the current development-branch build is push-triggered.
- The dashboard code and data are on the isolated branch; the production GitHub Pages site has not been changed.

### 5. End-to-end validation

The integrated workflow completed successfully:
- Official NSE Main Board and SME masters downloaded.
- Unified stock master built.
- Historical data refreshed incrementally.
- 85 sectoral/thematic constituent sources audited.
- Current snapshots validated against the stock master.
- Current snapshot mappings built.
- Dual RS and crossover datasets generated.
- Unit tests passed.
- Dashboard dataset validation passed.
- Data files published to the development branch.

## Scope and remaining boundaries

- BSE is deferred and is not a Phase 1 blocker.
- The full 170-index catalogue is retained, but only 34 of the 85 sectoral/thematic constituent CSV sources were found by the current public-URL audit.
- The 51 unresolved sources and 281 missing index-price mappings are explicitly reported; do not fabricate mappings or price series.
- Secondary weekly/monthly crossovers require effective-dated constituent history and are not yet generated. Nifty 500 weekly/monthly scans are operational.
- The stock discovery page is ready for review on the development branch. Publishing it to the production GitHub Pages site requires the user's explicit approval to merge the draft PR.

## Safety and calculation rules

- Free data only; no paid API or subscription.
- Nifty 500 remains the primary stock RS benchmark.
- RS is stock return minus benchmark return, in percentage points.
- Both RS values use aligned sessions and the same selected lookback.
- Preserve multiple index memberships and use a primary display association only for presentation.
- No historical membership is inferred from index launch dates or current snapshots.
- Missing/insufficient data stays blank with an explicit status.
- Keep BSE out of Phase 1.
- Do not merge the development branch without explicit user approval.
