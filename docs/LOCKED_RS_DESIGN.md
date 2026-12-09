# Locked index and stock relative-strength design

This document records the accepted top-down discovery rules for Phase 1.

## Locked decisions

1. Index universe: include the full available NSE index catalogue, categorized as broad-market, market-cap, sectoral, industry, thematic and strategy indices. Retain catalogue entries even when price history or constituent files are not currently available; show explicit coverage status rather than dropping them.
2. Selected-index stock list: show all verified constituents for the selected index, not only stocks passing an RS threshold.
3. Stock leader definition: maintain both leadership views:
   - Market-and-sector leaders: stock RS is positive versus Nifty 500 and versus the selected index.
   - Sector leaders: stock RS is positive versus the selected index, even when RS versus Nifty 500 is zero or negative.
   Also expose stocks positive versus Nifty 500 but negative versus the selected index as market leaders that lag their sector.
4. Period selector: 5D, 30D, 60D and 123D. A selected period controls the index-vs-Nifty500 and stock-vs-both-benchmarks calculations together.
5. Main Board and SME remain separately filterable.
6. Preserve all verified index memberships. A display default may select one primary index association, but it must not delete secondary memberships.
7. Official current constituent snapshots are valid only for their stated observation/effective date. Never backdate a current snapshot into historical weekly/monthly crossover calculations.
8. Missing prices, missing constituent files, stale series and insufficient history remain blank with explicit statuses; never substitute zero or inferred membership.

## Calculation rules

RS (percentage points) = index return (%) - Nifty 500 return (%).

For an N-session window, the index and Nifty 500 must use the exact same latest N+1 benchmark trading sessions. If any index observation is missing on one of those dates, that window is unavailable; do not extend the lookback silently by using older common dates.

Stock comparisons use the same rule with the stock, Nifty 500 and selected index aligned on identical dates. A positive RS is the distance above the zero line for that selected period. Weekly/monthly crossover signals remain a separate completed-candle calculation.

## Coverage boundary

The catalogue is broader than the currently downloaded price and constituent coverage. The index rotation output must retain every catalogue row and show whether the index price history supports each RS period. Constituent membership is independently sourced and date-stamped. A current snapshot is not historical membership.
