# Integrated V1 Implementation Notes

This build is additive to the existing repository. The original
`sector_rotation.py`, `sector_rotation.csv`, `stock_relative_strength.py`,
`stock_relative_strength.csv`, Google Sheets script, and existing dashboard data
contracts remain in place. New outputs have separate filenames.

## Stage 1 — exchange-aware data foundation

`scripts/data_foundation.py` imports user-supplied date-wise CSV and CSV-in-ZIP
price files for NSE or BSE. A row is accepted only when exchange, date, and the
source exchange security code (or symbol plus series when no code exists)
resolve to exactly one verified effective-dated listing. An ISIN supplied in
the price file is an additional equality check. There is no name/symbol-based
cross-exchange merge. NSE/BSE and Main Board/SME remain independent listing
fields. Conflicts and unmatched rows go to quarantine. Source content hashes,
file name, date and row counts are logged.

`validate_security_master`, `validate_listing_history`,
`validate_trading_calendar`, and `validate_corporate_actions` validate the
reference inputs. `calculate_coverage` compares prices only to verified open
calendar sessions and effective listings; missing rows are not interpreted as
holidays. `adjust_prices_asof` applies only an explicitly supplied verified
factor and only to pre-ex-date rows for a point-in-time view. It does not infer
factors from action names. Missing adjustment evidence stays `UNKNOWN`.

Input security master, calendar, membership, classification, corporate-action,
and fundamentals schemas are in [DATA_REQUEST.md](DATA_REQUEST.md). The legacy
`bhav_master.csv` is unchanged and cannot provide listing IDs or verified
segments. No verified reference master or normalized historical price store is
currently in the repository.

## Stage 2 — market overview

`scripts/market_environment.py` writes
`data/market_environment_history.csv`. It uses 21/63-session Nifty 500 returns,
50/200-session trend, Nifty 50/midcap/smallcap relative strength where present,
and Nifty 500 constituent breadth only when available. Score components are
the directional readings (positive/negative) and breadth (positive at 60% or
more, negative at 40% or less, neutral in between). Four or more positive or
negative readings, and at most two opposing readings, classify STRONG or VERY
WEAK; two or more net positive/negative readings classify SUPPORTIVE/WEAK; other
available mixtures classify NEUTRAL. Required 21/63 returns and 50-session
trend must exist or the environment is NOT AVAILABLE. The file records inputs,
score, and signal count. Missing breadth is omitted and disclosed, not assigned
zero.

The original dashboard remains the home page and links to separate Market
Overview, Stage 3, Stock Discovery, and Fundamentals pages. The new pages use
the new output CSVs and expose date/category/search or stock filters. No Google
Sheets tabs or payloads were changed.

## Stage 3 — sector and index rotation

The existing additive history engine uses Nifty 500 session counts 21/63/126/252.
Returns are `(close[t] / close[t-H] - 1) * 100`; RS is index return minus Nifty
500 return in percentage points. The session axis keeps dates found in the
source even when the benchmark close is absent, so a missing benchmark date
does not shift later horizons. One-session RS zero-line events are recorded in
the new history file. The legacy sector rotation file is unchanged.

`sector_rotation_v2.py` keeps the legacy score as a separate comparison. V2
components are percentile-normalized within date and category. Total weights:
21/63/126/252 RS = 4/8/12/16%; RS improvement = 20%; breadth = 20%; price trend
= 10%; leadership quality = 10%. Breadth requires complete coverage of all
verified exchange/segment partitions at each 20/50/200 DMA. Price trend uses
the directions of 21/63-session absolute returns. Leadership quality is the
inverse of top-five positive weighted contribution share. Missing components
are omitted from the partial numeric score and reduce coverage; partial rows
are marked PROVISIONAL and are not ranked alongside complete rows. Rankings
are independent by sector/thematic category.

V2 classifications: zero on either 1M/3M RS axis is NEUTRAL; positive 1M and
3M with non-negative improvement is LEADING; positive 1M/3M with negative
improvement is WEAKENING; positive 1M and negative 3M is IMPROVING; negative
1M/3M with positive improvement is EARLY ROTATION; negative 1M/3M with flat or
negative improvement is LAGGING. The old V1 quadrant remains intact.

Breadth uses actual positive listing closes for every scheduled exchange
session in each moving-average window; group partitions are not rolled up by
issuer. Top-five contribution requires verified point-in-time weights and 22
actual closes. Missing memberships/prices/weights remain unavailable.

## Stage 4 — stock relative strength and discovery

Daily RS is implemented in `stock_discovery.py` and exposed as the separate
`stock_rs_daily.py` entry point. For each listing/date and H in 5/30/60/123,
`RS_H_PP = (stock[t]/stock[t-H]-1)*100 - (Nifty500[t]/Nifty500[t-H]-1)*100`.
Nifty 500 session dates are the horizon axis, and stock prices are read only on
those exact dates. The existing stock-versus-own-index module/output is not
repurposed. Daily RS, weekly scanning, monthly scanning, and technical setup
entry points are separate scripts.

Weekly periods are Monday–Sunday; monthly periods are calendar months. The
scanner requires a verified, sourced NSE trading calendar and uses the last
scheduled Nifty 500 session in each period. It samples the trailing 123-session
return spread only when the period has completed and the listing has a price
on the exact period close and exact 123-session base date. It records both
fresh crossovers and ongoing side/streak state. Missing/unavailable observations
reset the positive streak and prevent bridging. If calendar coverage is absent,
the result is explicitly `PENDING CALENDAR VERIFICATION` and cannot signal.
Calendar coverage must reach the period boundary or a later verified session;
a file truncated at the latest market close cannot certify that close as the
final session of a still-open week or month.

`stock_technical.py` calculates 9/20/50/200 EMAs, recent EMA alignment/cross,
pullback distance, range contraction, volatility and volume contraction,
high/low structure, base depth/duration, and research-only candidate flags.
Weekly and monthly bars are sampled only from completed calendar periods.
Breakout/readiness and VCP/cup/flag classifications use practical, transparent
heuristics; they are not pattern guarantees or trading signals. Opportunity
components are RS 20%, trend 20%, consolidation 15%, volatility 10%, volume
10%, breakout proximity 10%, market support 10%, sector support 5%. A missing
component reduces coverage and produces a provisional score; only complete
scores are eligible for complete-score comparisons. Sector support requires a
verified effective-dated group-to-benchmark mapping and a complete V2 sector
score.

The display supports date, exchange, Main Board/SME, sector, industry, pattern,
opportunity and streak filters where output fields exist. The historical detail
panel shows exact-date price/volume/RS and computes displayed EMAs from those
observed closes. Missing segment/taxonomy inputs leave filters empty rather
than deriving labels from tickers.

## Stage 5 — fundamentals and alerts

`fundamentals.py` accepts wide company observations with reporting period,
publication date, source and verification status. For each historical as-of
date it selects only records published by that date. The score components use
documented threshold tiers for revenue/profit growth, profitability, cash flow,
debt/equity, capital efficiency, capex growth and order-book growth. Component
weights are 20/20/15/15/10/10/10%. Missing data is excluded from score value and
coverage; partial scores are provisional; only full scores are ranked within a
verified sector mapping. Piotroski F-score is calculated only if the current
and comparative published records contain all nine required tests; otherwise
it is unavailable.

`research_alerts.py` writes a deduplicated CSV alert feed for RS crossovers,
improvement, technical candidates, increasing verified fundamentals, and
verified company events. It sends no email, chat, or external notification.
No secrets or paid services were added.

## Production order and storage

The production update runs existing tests and the existing daily update or
backfill first, then Stage 3 rotation and participation, market environment,
V2 scorecard, daily stock RS, weekly/monthly scans, daily/weekly/monthly
technical setups, fundamentals, research-alert CSV generation, then the existing
commit/deployment/Sheets jobs.
Dashboard deployment and Google Sheets synchronization retain their existing
contracts. Data staging uses an explicit allowlist and excludes raw archives
and `security_prices.parquet`.

The current workflow runs on ephemeral GitHub-hosted runners. Because normalized
Parquet is intentionally excluded from Git and no persistent storage service is
approved or configured, the Stage 4/verified breadth calculations cannot access
locally imported Parquet on a later production run. A durable, authorized
storage/transfer path is still required before those calculations can be
populated continuously. Derived CSV history may also grow beyond a suitable Git
size; measure actual size and select storage/retention before broad backfill.

## Verification boundary

Regression tests were added for ingestion identity, effective-date boundaries,
price conflicts, calendar coverage, corporate-action factors, RS horizon
endpoints, missing benchmark/prices, completed periods, streaks, market regime,
partial scoring, look-ahead prevention, and verified alerts. The current Windows
environment has no runnable Python interpreter. Do not treat the tests as
passing until the test workflow runs on the code. No data pipeline or large
backfill was run while implementing this change.
