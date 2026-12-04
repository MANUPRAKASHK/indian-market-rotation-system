# Project Scope

## 1. Objective

Build a unified Indian equity-market monitoring and discovery system that detects:
- Market regime changes.
- Early sector and industry rotation.
- Broadening or narrowing participation.
- Emerging leadership in individual stocks.
- Constructive multi-month consolidations and early breakouts.
- Deterioration, distribution and risk conditions.

The objective is early, evidence-based discovery. A high score must not automatically mean a stock is a buy.

## 2. Universe hierarchy

| Layer | Coverage | Purpose |
|---|---|---|
| Market regime | Nifty 50, Nifty 500 and suitable breadth proxies | Understand market-wide conditions |
| Market-cap segments | Large, mid, small and micro-cap indices | Compare leadership by capitalisation |
| Official sector indices | Current NSE/Nifty sectoral index catalogue | Measure recognised sector performance |
| Thematic indices | Selected official thematic indices | Track cross-sector themes |
| Custom industries | Curated company baskets | Represent emerging or under-indexed industries |
| Stocks | Constituents and approved custom-basket members | Identify leaders and candidates |

Official indices, thematic indices and custom baskets must have separate identifiers and provenance. Do not merge overlapping indices into one ranking without an explicit de-duplication/aggregation method.

## 3. Coverage rules

- Maintain an index master with provider, index name, index code, category, launch date, base date, methodology URL, constituent source, review frequency and active status.
- Refresh the official index catalogue from authoritative provider documentation.
- Maintain constituent membership with effective-from/effective-to dates where obtainable.
- Preserve historical membership. If only current constituents are available for past periods, flag survivorship bias.
- Maintain stock-to-sector and stock-to-industry mapping with source and effective dates.
- Custom baskets require a written inclusion rationale, inclusion date, exclusion rule and review history.

## 4. Rotation interpretation

The system must not treat a flat or falling RS line as automatic weakness. It must distinguish:
- Price flat + RS flat + breadth stable: possible healthy consolidation.
- Price falling + RS flat/rising: relative resilience, but not an absolute uptrend or entry signal.
- Price flat + RS flat + breadth deteriorating: possible internal weakness/distribution.
- Price rising + RS falling: possible loss of leadership.
- Price and RS improving with expanding breadth: stronger evidence of emerging leadership.

Every classification should combine relative performance with absolute trend, breadth, volume and structure.

## 5. Outputs

- Daily market and index snapshot.
- Daily rotation/ranking changes.
- Weekly structural rotation review.
- Industry life-cycle classification.
- Stock leader and consolidation watchlists.
- Data-quality and risk flags.
- Historical score and classification archive.
- Backtesting and calibration reports.

## 6. Exclusions for V1

- No Telegram notifications.
- No broker order execution.
- No paid data subscription assumed.
- No exchange website scraping until access and reuse permission are confirmed.
- No hard-coded assumption that every index has sufficient history or a stable constituent set.
