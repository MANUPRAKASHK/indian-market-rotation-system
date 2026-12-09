# Phase 1 completion status

Last reviewed: 2026-12-09
Working branch: phase1/unified-stock-master
Production/default branch: unchanged

## Implemented foundations

- Unified stock-master builder and tests use ISIN as the cross-exchange identity; Main Board and SME remain separate.
- Daily NSE Bhav Copy history pipeline supports the configured equity and SME series.
- Nifty 500 stock RS calculator supports 5D, 30D, 60D and 123D excess-return windows using aligned sessions.
- Dual RS calculator supports Nifty 500 plus one selected, verified, date-effective secondary index. Undated or unverified memberships are not activated.
- Official constituent snapshot import has been executed successfully for Nifty Chemicals and Nifty India Defence. The run retrieved 20 and 22 constituents respectively, with 0 unmatched ISINs. Snapshot rows are not assigned fabricated effective dates.
- Index registry currently contains 170 rows: 158 NSE equity-index catalogue entries (24 broad-market, 34 sectoral, 51 thematic, 49 strategy) and 12 BSE reference entries requiring source verification.
- A weekly/monthly zero-line crossover scanner has been added. It uses period excess returns, excludes the newest resampled bucket, and uses the same triple-aligned sessions for the broad and secondary benchmark scans when secondary membership and prices are available.
- A stock discovery dashboard page has been added with 5D/30D/60D/123D selection, independent RS sorting, segment filtering and weekly/monthly crossover views.

## Validation already passed

- Unified stock master, Nifty 500 RS, constituent validation, dual RS and constituent importer tests passed in GitHub Actions.
- Weekly/monthly crossover scanner tests and Python compilation passed in GitHub Actions.
- Official NSE constituent snapshot workflow completed successfully for the two pilot indices.
- Historical backfill previously completed successfully for 150 sessions (2026-05-01 through 2026-12-08), covering 492,529 Bhav rows and 73 index series. This is an artifact, not a committed public data file.

## Still required before Phase 1 can be declared complete

1. Expand the constituent importer from the two pilot indices to the 85 NSE sectoral/thematic indices. The catalogue is present, but verified constituent download endpoints and schemas have not yet been established for the remaining indices.
2. Populate and validate effective-date-aware stock-to-index mappings. Current undated snapshots must remain inactive for historical or current RS until their effective/as-of dates are established.
3. Obtain and validate BSE equity and BSE SME security-master sources, and confirm how BSE-only securities will receive free daily price history. The existing NSE pipeline alone cannot cover BSE-only listings.
4. Generate real stock_dual_rs.csv and rs_zero_crossovers.csv from the complete, approved stock master and historical price files; validate coverage, statuses, aligned dates and sample securities.
5. Publish those outputs through the Phase 1 data workflow and connect the stock discovery page to real data; perform end-to-end dashboard validation.
6. Re-run the full Phase 1 acceptance checklist on the resulting integrated data.

## Scope safeguards

- Do not mark the phase complete based only on unit tests or the two-index pilot.
- Do not infer historical membership from an index launch date or an undated constituent snapshot.
- Do not label a benchmark RS-ready unless both membership and usable free index-price history are verified.
- Keep BSE-only price coverage gaps visible; never silently substitute an NSE proxy or a similarly named ticker.
- Keep development on the isolated Phase 1 branch until validation is complete and the user explicitly approves merging.
