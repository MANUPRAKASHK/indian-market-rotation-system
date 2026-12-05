# Constituent relative-strength module

## Purpose
For each verified index member, compare its return with the return of its own index over identical observed trading dates. This answers whether the stock is outperforming or underperforming its sector/index. Weight is contextual metadata only and is not used in ranking.

## Mapping file
Populate `config/index_constituents.csv` from an official, dated constituent list. Required columns:

- `INDEX`: exact index label used in `data/index_master.csv`
- `SYMBOL`: NSE equity symbol matching `data/bhav_master.csv`
- `AS_OF_DATE`: date the membership snapshot applies
- `WEIGHT_PCT`: optional weight if an official source provides it; leave blank otherwise
- `SOURCE_URL`: source page or downloadable file

Do not infer weights from market capitalisation. Do not carry a current constituent list backwards into historical dates.

## Measures
For each member and 5/20/60 observed sessions:
- Stock return (%) = current stock close / stock close at the matching lookback date - 1
- Own-index return (%) = current index close / index close at the same date - 1
- Relative strength spread (percentage points) = stock return - own-index return

Only dates with both stock and index prices are used. A window is unavailable until both series have enough aligned observations.

## Classification
- Leading: 5D and 20D relative-strength spreads are positive.
- Improving: 5D positive, 20D non-positive.
- Weakening: 5D non-positive, 20D positive.
- Lagging: both are non-positive.

This is a relative-performance classification, not a buy/sell signal. Volume confirmation, price-vs-moving-average trend and breadth are later additions.

## Current limitation
NSE Indices publishes constituent data products, and free public constituent lists may not include official index weights. The system must display weights as unavailable when not published in the accessible source. The current index universe contains 73 indices; constituent mappings need to be verified index-by-index before full coverage can be claimed.
