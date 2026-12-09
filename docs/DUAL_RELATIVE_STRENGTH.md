# Dual relative-strength calculation — Phase 1

## Output

Run `scripts/stock_dual_rs.py` to create `data/stock_dual_rs.csv`. The output carries:
- Stock excess return versus Nifty 500 for 5D, 30D, 60D and 123D.
- Stock excess return versus one verified primary sector/industry/thematic index for the same periods.
- The actual selected secondary index name and type, number of verified memberships, aligned session count and explicit availability status.

RS is measured in percentage points:
`stock return (%) - benchmark return (%)`.

## Same-session rule

For a stock with an active, verified secondary membership and available index prices, the stock, Nifty 500 and secondary index are inner-joined on dates. Both RS calculations use that identical triple-aligned date set and the same window endpoints. A window needs at least window + 1 aligned closes.

If no valid secondary membership exists, broad-market RS is still calculated from stock/Nifty 500 common dates and secondary RS remains blank. Unknown membership is not treated as a current membership.

## Mapping input

`data/reference/secondary_benchmark_mapping.csv` stores one row per ISIN/index association. Multiple associations are retained. The primary display association is the lowest numeric `benchmark_priority` among rows meeting all of these conditions:
- `verification_status=VERIFIED_OFFICIAL`
- known `effective_from` on or before the latest Nifty 500 date
- blank `effective_to` or `effective_to` on/after that date
- matching index price series exists in the index history

The priority is explicit data, not inferred from company names. Use sector/industry ahead of thematic only when that priority is deliberately entered and supported by the mapping evidence. Every additional association remains in the mapping file even though one is selected for the primary display column.

The existing user-supplied Chemicals and India Defence lists have unknown as-of dates and are intentionally NOT copied into this active mapping file. They remain in `index_constituent_snapshots.csv` for later source/date verification. Therefore those securities will show `BENCHMARK_UNAVAILABLE` until an official dated membership is verified and entered here.

## Status meanings

- `AVAILABLE`: verified membership and triple-aligned price series exist.
- `BENCHMARK_UNAVAILABLE`: no active verified mapping at the calculation date.
- `INDEX_PRICE_HISTORY_UNAVAILABLE`: mapping exists, but the selected index series is absent.
- `NO_COMMON_PRICE_SESSIONS`: the three series have no common dates.
- `NO_PRICE_SERIES`: stock price history is absent.
- Missing return windows remain blank, never zero.

## Run

```bash
python scripts/stock_dual_rs.py \
  --stock-master data/reference/unified_stock_master.csv \
  --bhav data/phase1_history/bhav_history.csv \
  --indices data/phase1_history/index_history.csv \
  --mappings data/reference/secondary_benchmark_mapping.csv \
  --out data/stock_dual_rs.csv
```
