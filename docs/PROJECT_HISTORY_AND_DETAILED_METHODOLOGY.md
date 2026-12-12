# Project History, Five-Phase Blueprint and Detailed Operating Methodology

**Project:** Indian Market Rotation & Stock Discovery System  
**Version:** V1 design and implementation record  
**Working branch:** `codex/five-stage-v1`  
**Primary benchmark:** Nifty 500  
**Universe:** NSE + BSE Main Board (SME is deferred from V1 calculations)  
**Data policy:** Free/public sources first, subject to source terms and reuse permissions  
**Purpose:** Research, monitoring and early opportunity discovery; not automated investment advice or order execution.

> This document is the consolidated project record. It explains the original objective, the repository assessment, the decisions and corrections made during development, why the architecture became five phases, the final scope of each phase, the detailed Phase 5 methodology, and the remaining operational dependencies. A design or passing synthetic test is not proof that real-world data coverage is complete.

---

## 1. Executive summary — what we are building

We are building one connected system to answer five questions in sequence:

1. **Can we trust the market and stock data?**
2. **What is the overall Indian market environment?**
3. **Which sectors, industries, themes and indices are strengthening or weakening relative to Nifty 500?**
4. **Which stocks are leading inside strong sectors, and which individual stocks are just beginning to outperform regardless of their sector?**
5. **Do the companies behind the price action have improving growth, profitability, cash flow, balance-sheet strength and business expansion?**

The final user experience is an interactive dashboard. It should allow movement from market overview → sector rotation → stock discovery → individual stock details → fundamental quality. Filters, rankings, historical comparisons and alerts should be driven by the same underlying data and calculations. Excel/CSV outputs remain useful for review and export, but the intended main interface is a web dashboard that can be opened on desktop or Android.

The system is designed to identify **early, evidence-based improvement**, not simply rank stocks that have already rallied. Relative strength is important, but it is not used alone. Market regime, sector participation, price structure, data confidence and fundamental quality provide context.

---

## 2. How the project began

### 2.1 Initial direction

The project began as an Indian equity sector/index rotation and stock-discovery framework. The initial practical direction was to use the existing NSE daily-data pipeline and its master CSV rather than rebuild the entire repository. We wanted the sector-rotation logic to begin working while short histories such as 5-day and 20-day observations accumulated, rather than wait until a long history was available.

The early design discussed:
- Automated daily NSE data retrieval and a master price file.
- Index and sector performance relative to Nifty 500.
- Short-, medium- and longer-term relative strength.
- Rotation classifications such as Leading, Improving, Weakening and Lagging.
- Market regime and breadth.
- Sector and stock discovery.
- An interactive dashboard and later Google Sheets/automation integration.

An early provisional sector-strength concept considered short/medium/long windows and an indicative weighting of 30% / 50% / 20%. This was a starting hypothesis, not a final locked scoring model. The project later moved toward separate transparent horizon readings and a richer scorecard so that a single composite could not hide conflicting timeframes.

### 2.2 The existing repository was inspected before extending it

The project continued in the existing GitHub repository, `MANUPRAKASHK/indian-market-rotation-system`, rather than creating a new project.

The read-only assessment found that:
- An NSE daily CSV pipeline and index history already existed.
- The repository already had index-level relative-strength/rotation work and an existing dashboard.
- The legacy sector-rotation output and existing stock-versus-own-index calculations were useful and needed to be preserved.
- BSE stock-price ingestion and a verified exchange-aware stock-price store were not yet complete.
- Stock RS versus Nifty 500 at the requested 5/30/60/123-session horizons was not fully implemented.
- Weekly/monthly completed-period zero-line scans were not yet implemented.
- Sector/industry mappings, verified effective-dated listing identities, and point-in-time fundamentals were incomplete or absent.
- The original dashboard was primarily an index view rather than the complete market-to-sector-to-stock-to-fundamental workflow.

This assessment changed the implementation strategy: **extend the working repository additively and preserve existing contracts**, instead of replacing the old pipeline or changing existing CSV schemas without need.

### 2.3 Why we formalised five phases

The project had several interdependent requirements. A stock RS score is unreliable if the security identity is wrong; sector participation is unreliable without historical membership; a weekly crossover is unreliable without a verified exchange calendar; and fundamental scoring can create look-ahead bias if the publication date is ignored.

The work was therefore organised into five dependent phases, each with a clear input and output:

1. Data Foundation.
2. Market Overview.
3. Sector & Thematic Rotation.
4. Stock Discovery.
5. Fundamental Analysis.

The dashboard is the presentation layer across these five phases, not a sixth analytical phase.

---

## 3. Important changes and why they were made

This section records the main evolution of the design.

### 3.1 From an NSE-only starting point to NSE + BSE

**Initial position:** the existing automated NSE pipeline was the practical starting point.

**Change:** the target data foundation became NSE and BSE, with exchange-specific records and source provenance.

**Reason:** a system that covers only NSE can miss BSE-listed securities and can misrepresent the listing history of dual-listed companies. A stock's NSE and BSE listings can have different exchange codes, listing dates, report formats and price observations.

**Final rule:** preserve NSE and BSE listing records separately. Link two listings to one security only when authoritative identity evidence supports the link. Never merge solely because the ticker or company name looks similar.

A historical-data ingestion path was subsequently added for both NSE and BSE EOD files, with raw-source retention, hashes, date validation and a combined normalized Parquet output. The historical backfill workflow must still be treated as pending until its run and coverage checks are verified.

### 3.2 SME was initially in the broad universe, then deferred

**Initial consideration:** NSE and BSE Main Board and SME were discussed as part of the broad market universe.

**Change:** V1 calculations were narrowed to Main Board only; SME remains explicitly outside the V1 stock-discovery universe.

**Reason:** SME coverage, identifiers, liquidity, listing history, corporate actions and data quality need separate treatment. Mixing SME and Main Board without verified segment classification can contaminate rankings and create misleading comparisons.

**Final rule:** retain segment as an explicit data field, but only verified Main Board listings enter V1 calculations. SME is deferred, not silently mixed into Main Board.

### 3.3 Nifty 500 became the common benchmark

**Initial direction:** compare indices/sectors with Nifty 500 and develop stock-relative-strength views.

**Change:** Nifty 500 was confirmed as the primary benchmark for individual stock RS and the sector/index relative-performance framework.

**Reason:** using a consistent broad-market benchmark makes the meaning of positive and negative RS comparable across stocks and groups. It also matches the user's intended discovery question: is this stock or sector outperforming the broad Indian equity universe?

**Final rule:** do not substitute Nifty 50 or another index when Nifty 500 data is missing. Missing benchmark observations must be reported as unavailable.

### 3.4 Stock RS horizons were clarified

The stock horizons were fixed as:
- 5 completed trading sessions.
- 30 completed trading sessions.
- 60 completed trading sessions.
- 123 completed trading sessions.

The requested user-facing labels are 5D, 30D, 60D and 123D. These values represent stock return minus Nifty 500 return over the same exact benchmark-session endpoints, in percentage points.

This is not the same as a stock's return, its own-index RS, or an arbitrary ticker ranking. The pre-existing stock-versus-own-index calculation remains a separate legacy measure and must not be repurposed.

### 3.5 Sector/index horizons were separated from stock horizons

Sector and index rotation uses:
- 21 sessions (approximately 1 month).
- 63 sessions (approximately 3 months).
- 126 sessions (approximately 6 months).
- 252 sessions (approximately 1 year).

**Reason:** sector rotation needs a longer structural view than a short-term stock scan. Keeping the horizon sets distinct avoids confusing daily stock RS with multi-month sector leadership.

### 3.6 Weekly and monthly RS crossovers use completed candles

The user wanted early movers that are just crossing the RS zero line, not stocks that have already been leaders for a long time.

**Final rule:** weekly and monthly scans use completed calendar periods only, based on a verified trading calendar. A still-open week or month cannot create a confirmed crossover. The scan records crossover direction/date and ongoing above/below-zero state. Missing observations break the sequence; the system must not bridge a missing period and invent a crossover.

### 3.7 Market regime was added as context, not as a stock veto

The user highlighted that the Indian market can remain weak, range-bound or uneven for extended periods. A stock or sector may be quietly building a base while relative strength is flat, and a single RS score could miss this.

**Change:** Stage 2 explicitly classifies the broader market environment, while Stage 3/4 retain their own observations.

**Reason:** the market environment should contextualise the strength of evidence, not automatically suppress every stock that is consolidating during a weak market.

The system must distinguish:
- Price rising and RS rising.
- Price flat and RS flat with stable participation.
- Price falling while RS is flat/rising (relative resilience, but not proof of an uptrend).
- Price rising while RS is falling (possible loss of leadership).
- Price and RS improving with breadth expansion.

### 3.8 Breadth and concentration were added to avoid relying on index returns alone

The system evolved beyond index return rankings to include:
- Percentage of eligible constituents above 20 DMA.
- Percentage above 50 DMA.
- Percentage above 200 DMA.
- Participation across verified exchange/segment partitions.
- Weighted top-five contribution/concentration where verified point-in-time membership and weights exist.

**Reason:** a sector index may rise because a small number of large constituents are carrying it. Breadth and concentration help determine whether leadership is broad or narrow.

Missing historical constituent membership or weights must remain unavailable; current constituents must not be projected backwards without disclosure.

### 3.9 Consolidation methodology was made explicit

The user wanted long consolidations and early bases to remain discoverable, including multi-year flat bases and contraction structures, even when RS temporarily flattens.

**Final method:** combined weekly closing-price and weekly high/low analysis:
- Weekly closing prices define the main consolidation zone.
- Weekly highs and lows reveal true extremes, intraperiod volatility, rejection and wick behaviour.
- The system should evaluate contraction, pullback depth, higher lows or repeated support, volume contraction and breakout proximity.
- A falling or flat RS line alone must not discard a long base.
- Consolidation is not automatically accumulation; distribution risk remains a separate interpretation.

New listings are treated adaptively:
- Under 3 months: price discovery; limited structural scoring.
- 3–6 months: early base formation.
- 6–12 months: emerging consolidation.
- 1–2 years: developing/established base using available 26/52/78-week windows.
- Over 2 years: full 26/52/78/104-week analysis where history exists.

Insufficient history is a confidence limitation, not a negative score.

### 3.10 Data integrity rules became stricter

The system now explicitly avoids:
- Symbol-only identity matching across exchanges.
- Arithmetic conversion or guessing of BSE identifiers.
- Invented listing dates or effective dates.
- Filling missing price rows with stale closes.
- Treating missing sessions as holidays.
- Mixing adjusted and unadjusted prices within one return window.
- Assuming corporate-action adjustments when the factor is not verified.
- Treating missing breadth, membership, classifications or fundamentals as zero.
- Using current sector membership as historical membership without a survivorship-bias warning.

These controls were added because apparently complete charts and rankings can still be wrong when identity, calendar, corporate-action or point-in-time inputs are wrong.

### 3.11 Free data first became an explicit policy

The first version prioritises freely accessible official NSE/BSE reports and official company filings, subject to the applicable access, storage and reuse terms.

Paid data is not assumed. It should only be considered after documenting a material gap in coverage, history, corporate actions, timeliness, corrections, permitted automation or licensing.

Free access does not automatically grant permission for unlimited automated scraping, redistribution or commercial display.

### 3.12 The final stock-discovery scope was simplified to two views

Earlier designs included multiple technical-pattern tabs, candidate scores and broad stock-leadership categories. The user then narrowed Phase 4 to two clearly defined views. This latest decision takes precedence over earlier broader discovery proposals.

**Part 1 — Sector-led stock discovery**
1. Identify sectors outperforming Nifty 500.
2. Select an outperforming sector.
3. Show all eligible stocks in that sector.
4. Rank those stocks strongest to weakest.
5. Show RS readings and RS acceleration across 1 week, 2 weeks, 3 weeks, 1 month and 3 months.

**Part 2 — Independent RS zero-line crossovers**
1. Scan the entire eligible NSE + BSE Main Board stock universe.
2. Find stocks whose weekly RS crosses from below zero to above zero.
3. Separately find stocks whose monthly RS crosses from below zero to above zero.
4. Show the stock's sector and exchange.
5. Do not require the stock's sector to be outperforming.

The distinction is deliberate:
- Part 1 finds leaders within sectors already outperforming.
- Part 2 finds emerging individual leaders before their sector necessarily becomes strong.

The two views must be displayed separately, with no duplicate stock rows in the master display where the same verified security has both exchange listings. The underlying exchange-specific listing records remain preserved.

The RS acceleration columns in Part 1 are:
- 1 week = 5 sessions.
- 2 weeks = 10 sessions.
- 3 weeks = 15 sessions.
- 1 month = 21 sessions.
- 3 months = 63 sessions.

The interface should show the actual RS values and an explicit direction/state (accelerating/improving, flattening, or deteriorating) rather than treating a positive RS value as automatically accelerating.

### 3.13 The dashboard evolved from a static report to the primary interactive interface

The user clarified that a static Excel dashboard was not the expected final result.

The target is a web-based interactive dashboard connected to the GitHub data pipeline, with downloadable/exportable Excel/CSV outputs. The dashboard should support:
- Market overview and market regime.
- Clickable sector rankings and sector detail.
- Sector-to-stock navigation.
- The two agreed stock-discovery views.
- RS horizon selection and sortable columns.
- Stock detail and historical data.
- Fundamental quality view.
- Historical comparison and research-alert feed.
- Filters for exchange, sector, industry/theme where verified, RS period and classification.

The final dashboard is the unified front end for all five phases, not an extra phase.

---

## 4. Final five-phase architecture

## Phase 1 — Data Foundation

### Objective

Build one reliable, auditable, exchange-aware source of truth for securities, listings, prices, indices, calendars, corporate actions, classifications, memberships and fundamentals.

### Main inputs

1. NSE daily EOD equity files.
2. BSE daily EOD equity files.
3. NSE/BSE security and listing reference records.
4. Nifty 500 and other official index history.
5. Verified exchange trading calendars.
6. Corporate-action records and adjustment factors.
7. Effective-dated sector/industry/theme classifications.
8. Effective-dated index constituents and weights.
9. Listing history, including exchange-specific IPO/listing dates.

### Identity and listing model

A security and a listing are different concepts:
- `SECURITY_ID` identifies the underlying verified tradable security.
- `LISTING_ID` identifies a particular exchange listing.
- NSE and BSE listings always retain their own listing IDs, exchange codes and effective dates.
- Two listings may share a security ID only when authoritative identity evidence proves they represent the same security.
- A symbol/company-name match is not sufficient proof.
- Different share classes or instruments must not be merged.

### Price normalisation

Normalize each exchange source to a common price contract:
`TRADE_DATE, SECURITY_ID, LISTING_ID, ISIN, EXCHANGE, LISTING_SEGMENT, EXCHANGE_SECURITY_CODE, SYMBOL, SERIES, OPEN, HIGH, LOW, CLOSE, VOLUME, PRICE_ADJUSTMENT_STATUS, PRICE_SOURCE, VERIFICATION_STATUS`.

The importer must:
- Preserve source file name, exchange, report date and SHA-256 hash.
- Preserve original raw files where permitted.
- Validate the actual trade date inside the report.
- Match a price row only to exactly one verified, effective-dated listing.
- Quarantine unmatched, ambiguous or conflicting rows.
- Avoid silent duplicate deletion or stale price filling.
- Keep adjusted/unadjusted basis explicit.
- Leave adjustment status UNKNOWN when evidence is insufficient.

The combined NSE/BSE historical EOD ingestion path is intended to build `data/processed/eod_prices.parquet` plus a source manifest. The earlier exchange-aware V1 foundation also defines `data/normalized/security_prices.parquet`. These are distinct implementation paths/contracts in the repository and must be reconciled deliberately before the final operational pipeline chooses one canonical store. Do not silently assume that creating one automatically populates the other.

### Coverage and quality controls

Coverage must be calculated against verified open exchange sessions and effective listings. A missing row is not automatically a holiday. Track:
- Available and missing sessions.
- Rows by exchange and segment.
- Duplicate/conflicting observations.
- Unmatched or quarantined observations.
- Identifier and ISIN coverage.
- Price adjustment status.
- Source availability and report date.
- Data freshness and historical depth.

### Why Phase 1 is first

Every later phase depends on correct identity, price history, calendar and provenance. A mathematically correct RS formula applied to a wrong listing or mixed price series is still a wrong result. Phase 1 prevents those errors from being hidden by attractive dashboards.

### Outputs

- Verified security/listing master.
- Normalized daily prices.
- Index history and index master.
- Trading calendar.
- Corporate-action and adjustment records.
- Verified classifications and index memberships.
- Source manifest, coverage report and quarantine.
- Data-readiness report.

---

## Phase 2 — Market Overview

### Objective

Describe the broad Indian market environment so sector and stock strength can be interpreted in context.

### Main observations

1. Nifty 500 returns over 21 and 63 sessions.
2. Nifty 500 price trend versus 50-session and 200-session references.
3. Broad index leadership where relevant data exists (Nifty 50, Midcap, Smallcap and other approved broad indices).
4. Nifty 500 constituent breadth, when verified point-in-time constituents and prices are available.
5. Overall direction and consistency of the available signals.

### Market environment labels

The system should use clear states such as:
- SUPPORTIVE.
- NEUTRAL.
- WEAK.
- STRONG / VERY WEAK where the implemented evidence threshold supports those stronger labels.
- NOT AVAILABLE when required input history is missing.

The current implementation uses directional readings from 21/63-session returns and 50/200-session trend, with breadth added only when available. Missing breadth is omitted and disclosed, not treated as a negative reading. Required history must exist before a definitive market label is emitted.

### Why this phase is necessary

A stock can outperform Nifty 500 during a falling market while still declining in absolute price. Another stock may be building a long base while its RS is flat. The market regime tells the user whether leadership is broad, selective, improving or deteriorating; it must not be used as an automatic veto on all individual discoveries.

### Outputs

- Daily market-environment history.
- Market regime and trend indicators.
- Broad-index comparison.
- Breadth indicators where available.
- Market overview dashboard panel.

---

## Phase 3 — Sector & Thematic Rotation

### Objective

Identify which recognised sectors, thematic indices and verified industry groups are outperforming Nifty 500, which are improving, and whether leadership is broadening or concentrated.

### Universe hierarchy

Keep distinct categories for:
- Official broad-market indices.
- Official sector indices.
- Official thematic indices.
- Market-cap indices.
- Verified custom industry baskets.

Do not combine overlapping indices into a single industry rank without an explicit aggregation/de-duplication method.

### Relative-strength calculations

For a group/index and horizon H:
[
Return_H = (Close_t / Close_{t-H} - 1) 	imes 100
]

[
RS_H = GroupReturn_H - Nifty500Return_H
]

RS is expressed in percentage points. Positive RS means outperformance over the same horizon; negative RS means underperformance.

The structural horizons are 21/63/126/252 sessions. Store the individual horizons rather than relying only on a blended score.

### Rotation interpretation

The system tracks:
- RS level.
- Change/improvement in RS.
- Absolute price trend.
- Breadth/participation.
- Leadership concentration.
- Classification and confidence.

Labels include:
- LEADING.
- IMPROVING.
- WEAKENING.
- LAGGING.
- EARLY ROTATION.
- NEUTRAL / unavailable where evidence is incomplete.

A falling RS line is not by itself enough to call a sector weak. For example, a sector in a multi-month consolidation may have flat RS while its internal breadth stabilises. Conversely, a rising index can hide narrow leadership if only a few constituents contribute most of the gain.

### Breadth

Where verified constituents and exact-date prices exist, calculate:
- Percentage above 20 DMA.
- Percentage above 50 DMA.
- Percentage above 200 DMA.

Do not aggregate across exchange/segment partitions if coverage is incomplete. Use only verified effective-dated membership for each date.

### Concentration

Calculate the share of positive weighted contribution attributable to the top five constituents only when:
- Membership is verified for that date.
- Weights are point-in-time and sourced.
- Required price history exists.

A high top-five share indicates narrow leadership; it is not the same as broad sector participation.

### Why this phase is necessary

Sector index performance alone can be misleading. The user wants to know whether a sector is truly outperforming, whether participation is expanding and whether leadership is concentrated. This phase produces the sector list that drives Part 1 of stock discovery.

### Outputs

- Sector/index RS history.
- Rotation classifications and rankings.
- Breadth history.
- Top-five concentration.
- Sector scorecard.
- Sector rotation dashboard.

---

## Phase 4 — Stock Discovery (final agreed scope: exactly two views)

### Objective

Discover stock-level leadership using two complementary routes, without creating additional discovery engines.

### Shared stock RS calculation

For each verified Main Board listing and each stock horizon H = 5/30/60/123 benchmark sessions:

[
StockReturn_H = (StockClose_t / StockClose_{t-H} - 1) 	imes 100
]

[
Nifty500Return_H = (Nifty500Close_t / Nifty500Close_{t-H} - 1) 	imes 100
]

[
StockRS_H = StockReturn_H - Nifty500Return_H
]

Use exact Nifty 500 session endpoints. A stock must have an observed close at both endpoints. Do not forward-fill a missing stock price. Do not mix price adjustment bases within the calculation window. Preserve separate exchange listings in the data layer.

### Part 1 — Sector-led stock discovery

**Question answered:** Among the sectors already outperforming Nifty 500, which individual stocks are the strongest and which are the weakest?

Procedure:
1. Read Stage 3 sector/index RS and identify outperforming sectors.
2. Rank sectors using the agreed sector horizons and rotation context.
3. For each selected sector, retrieve all eligible verified Main Board stocks with a valid effective-dated sector mapping.
4. Calculate each stock's RS versus Nifty 500.
5. Rank the stocks strongest to weakest within the sector.
6. Display five RS windows:
   - 1 week = 5 sessions.
   - 2 weeks = 10 sessions.
   - 3 weeks = 15 sessions.
   - 1 month = 21 sessions.
   - 3 months = 63 sessions.
7. Show RS acceleration/improvement separately from RS level.
8. Retain weak stocks in the selected strong sector's list; do not hide them. This makes sector participation and leadership dispersion visible.

Suggested columns:
- Rank.
- Company / symbol.
- Exchange listing(s).
- Sector.
- RS 1W.
- RS 2W.
- RS 3W.
- RS 1M.
- RS 3M.
- Change in RS / acceleration state.
- Data coverage/status.

The acceleration label must be based on the change in RS readings across comparable observations, not simply whether RS is positive. A stock can have positive but decelerating RS, or negative but improving RS.

### Part 2 — Independent weekly/monthly RS zero-line crossovers

**Question answered:** Which individual stocks are beginning to outperform Nifty 500, regardless of whether their sector is outperforming?

Procedure:
1. Scan the entire eligible verified NSE + BSE Main Board universe.
2. Calculate the documented trailing 123-session stock-versus-Nifty 500 RS spread on completed weekly and monthly period ends.
3. Detect a weekly crossover when the previous completed weekly observation was below zero and the latest completed weekly observation is above zero.
4. Detect a monthly crossover independently using completed calendar months.
5. Record crossover direction, crossover date, current RS value, previous RS value and ongoing above-zero state/streak.
6. Display verified sector, industry/theme if available, and exchange.
7. Do not require positive sector RS. The sector may be weak, neutral or improving; the point is to detect individual emerging leadership before sector confirmation.

Weekly and monthly scans must remain separate. An in-progress week or month cannot generate a confirmed signal. A missing observation breaks the sequence; it cannot be bridged.

### How the two views complement each other

| Result | Interpretation |
|---|---|
| Sector outperforming + stock RS strong | Stock is participating in established sector leadership |
| Sector outperforming + stock RS weak | Sector leader is not necessarily every constituent |
| Sector weak + stock crosses RS zero | Potential early individual leader before sector rotation |
| Sector weak + no crossover | No current RS crossover evidence |

### Display and duplicate handling

A security listed on both exchanges must not be double-counted as two independent companies in the user-facing master list. The underlying listing rows remain exchange-specific. Display the available listings and use a verified SECURITY_ID relationship for consolidation. If the relationship is not verified, keep the records separate and disclose it.

### What is deliberately not part of the current Phase 4 scope

The repository has earlier technical-pattern calculations and dashboard controls for EMA, consolidation, VCP, flags and other setups. Those were part of a broader early design. The user's latest explicit instruction narrows the active stock-discovery interface to the two views above. Do not let a technical-pattern score, an independent third leader engine or a generic opportunity score replace these two agreed views. Existing calculations may be retained as supporting research fields only where useful, but they are not a third discovery category.

### Why this phase is necessary

Part 1 identifies the strongest stocks inside sectors that have already demonstrated broad-market outperformance. Part 2 prevents the system from missing an individual company that begins outperforming before its sector does. Together they cover confirmed group leadership and early independent leadership without conflating the two.

### Outputs

- Sector-led stock ranking and RS acceleration table.
- Independent weekly crossover list.
- Independent monthly crossover list.
- Stock-to-sector classification.
- Historical RS and crossover records.
- Interactive stock-discovery dashboard.

---

## Phase 5 — Fundamental Analysis (detailed methodology)

### 5.1 Objective

Determine whether a stock's improving market behaviour is supported by improving business performance and financial quality.

This phase is not intended to find the cheapest stock or mechanically buy the highest-scoring company. It is intended to answer:
- Is revenue growing?
- Are profits growing along with revenue?
- Is the company profitable and improving margins?
- Are reported profits supported by operating cash flow?
- Is debt manageable or improving?
- Is capital being used efficiently?
- Is the company expanding capacity or investing for future growth?
- Is there a credible, disclosed order book or business pipeline?
- Are the financial improvements consistent over time?
- Were the figures actually public on the historical date being evaluated?

Fundamentals should complement the price/RS discoveries from Phase 4. A strong fundamental score does not automatically imply good timing, and a strong chart does not prove financial quality.

### 5.2 Point-in-time rule — the most important safeguard

Every fundamental observation must contain:
- Security ID.
- Financial period end.
- Period type (quarterly, half-yearly, annual, etc.).
- Publication date.
- Source.
- Verification status.
- Values with explicit units and consolidation basis.

For an as-of date T, only observations with publication date on or before T may be used.

[
EligibleFundamentalData(T) = {x : PublicationDate(x) leq T}
]

This prevents look-ahead bias. For example, a March-quarter result published in May must not appear in a historical dashboard dated 31 March. The period end and publication date are different facts.

The system selects the latest eligible published observation for each security as of the chosen date. Historical score records should preserve the actual period end, publication date and source.

### 5.3 Required source and input data

Preferred sources:
1. NSE/BSE company filings and financial results.
2. Official company annual reports and investor presentations.
3. Official company announcements for capex, capacity, projects and order books.
4. Other sources only as supplementary and clearly labelled, with values reconciled to official disclosures.

Required/desired input fields include:
- Revenue and revenue growth percentage.
- Net profit and net profit growth percentage.
- Operating profit and operating margin.
- EPS.
- ROE.
- ROCE.
- Debt/equity.
- Cash flow from operations (CFO).
- Free cash flow (FCF).
- Promoter holding and change in promoter holding.
- Capex growth.
- Order-book growth.
- Additional Piotroski inputs: ROA, current ratio, shares outstanding, gross margin, asset turnover and long-term debt.
- Source, verification status, reporting period, publication date and units.

Standalone and consolidated figures must not be mixed without an explicit label. Currency, scale (rupees, lakh, crore), percentage units and accounting period must be consistent.

### 5.4 Fundamental quality score — current V1 structure

The current code defines a transparent 100-point weighted score with seven components:

| Component | Weight | What it measures | Why it is included |
|---|---:|---|---|
| Growth | 20% | Revenue growth and net-profit growth | Identifies businesses expanding sales and earnings |
| Profitability | 20% | Operating margin and positive net profit | Checks whether growth translates into profitability |
| Cash flow | 15% | Positive CFO and non-negative FCF | Checks whether accounting earnings are supported by cash |
| Balance sheet | 15% | Debt/equity | Penalises excessive leverage and rewards lower debt burden |
| Capital efficiency | 10% | ROE and ROCE | Measures returns generated from capital employed |
| Expansion | 10% | Capex growth | Captures investment in future capacity/growth |
| Order book | 10% | Order-book growth | Captures disclosed forward business visibility where relevant |
| **Total** | **100%** |  |  |

The score is a research-quality score, not a valuation score and not a buy/sell recommendation.

### 5.5 Current V1 scoring tiers

The current implementation uses simple, inspectable threshold tiers. These are deliberately easy to audit and should be calibrated only after sufficient real historical data is available.

**Growth**
- Revenue growth: negative = 0; 0% to below 10% = 50; 10% or higher = 100.
- Net-profit growth: same tiers.
- Growth component is the average of the available revenue-growth and profit-growth sub-scores.

**Profitability**
- Operating margin: negative = 0; 0% to below 10% = 50; 10% or higher = 100.
- Positive net profit = 100; non-positive net profit = 0.
- Profitability component is the average of available sub-scores.

**Cash flow**
- CFO positive = 100; CFO zero or negative = 0.
- FCF non-negative = 100; FCF negative = 0.
- Cash-flow component is the average of available sub-scores.
- If one input is missing, the other may contribute, but coverage is reduced.

**Balance sheet**
- Debt/equity is scored on a decreasing leverage scale:
  - Debt/equity at or below 0 = 100.
  - Above 0 and up to 0.5 = 75.
  - Above 0.5 and up to 1 = 50.
  - Above 1 = 0.
- Negative debt/equity is not automatically accepted as meaningful without source/accounting validation; the raw value must remain available for review.

**Capital efficiency**
- ROE and ROCE each use:
  - Below 0% = 0.
  - 0% to below 10% = 50.
  - 10% to below 15% = 75.
  - 15% or higher = 100.
- The component averages available ROE/ROCE sub-scores.

**Expansion**
- Capex growth: negative = 0; 0% to below 10% = 50; 10% or higher = 100.
- Capex growth is a signal of investment, not proof of successful execution. It must be read with cash flow, debt and subsequent capacity/revenue evidence.

**Order book**
- Order-book growth: negative = 0; 0% to below 10% = 50; 10% or higher = 100.
- Order-book growth is relevant only for companies where order books are meaningful and disclosed. It should be NOT APPLICABLE for business models where it is not a meaningful metric, rather than treated as a failure.

### 5.6 Missing data, score coverage and ranking

A missing metric must not be assigned zero. The component is unavailable, the coverage percentage falls, and the score is provisional.

[
Coverage = sum Weights of available components
]

[
FundamentalScore =
rac{sum (ComponentScore 	imes ComponentWeight)}
{sum Weights of available components}
]

The score is calculated only over available components, while coverage tells the user how much of the intended score is supported by data.

Statuses:
- ACTIVE: all seven components are available (100% coverage), source is verified.
- PROVISIONAL: some components are available, but coverage is incomplete.
- NOT AVAILABLE: no usable component data.
- PENDING VERIFICATION: source/record is not verified.
- DATA QUALITY ERROR: conflicting or invalid mappings/inputs.

Only complete, verified scores should be compared as full-score rankings. Provisional scores must be visually distinguished and must not be ranked as if they had equal evidence coverage.

### 5.7 Piotroski F-score — separate supporting measure

The system also calculates the Piotroski F-score when the current and comparative financial statements contain all required inputs. It is a separate 0–9 score, not mixed into the 100-point fundamental quality score.

The nine checks represented in the implementation are:
1. Positive return on assets.
2. Positive operating cash flow.
3. Improvement in return on assets.
4. Reduction in leverage (debt/equity).
5. Improvement in current ratio.
6. No increase in shares outstanding.
7. Improvement in gross margin.
8. Improvement in asset turnover.
9. Operating cash flow greater than net profit.

Each satisfied test contributes one point. If required current or comparative inputs are missing, the F-score is unavailable rather than estimated.

### 5.8 Why include capex and order-book growth

The project is interested in emerging industries and companies that may be building capacity before the full earnings benefit appears. Capex growth can reveal investment in expansion, while order-book growth can indicate forward revenue visibility for project/order-driven businesses.

These measures are not universal:
- Capex can be debt-funded or poorly allocated.
- A large order book can have low margins, delayed execution or cancellation risk.
- Order books are not equally meaningful for banks, consumer businesses, software services and other models.

Therefore, the score must show the underlying metric and source, and the dashboard must allow NOT APPLICABLE where appropriate. V1's simple score tiers are a starting rule and require calibration by industry before being treated as comparable across every business model.

### 5.9 Promoter holding and governance context

Promoter holding and changes are retained as research fields, not currently part of the seven-component weighted score. They can be used as context:
- Promoter holding trend.
- Pledged shares, when verified.
- Material changes in ownership.
- Related-party transactions or governance disclosures, where reliable structured data exists.
- Auditor qualifications, regulatory actions and other material disclosures.

These fields require source and date validation. They should not be scored from unverified secondary snippets.

### 5.10 Sector-aware interpretation

Fundamental metrics differ by business model and industry. For example:
- Debt/equity has a different interpretation for banks and NBFCs than for industrial manufacturers.
- Order book is central to some engineering/defence/project businesses but irrelevant for many consumer businesses.
- Capex intensity differs between asset-heavy manufacturing and asset-light services.
- ROE/ROCE thresholds may not be directly comparable across sectors.

The initial V1 score is a transparent common baseline. Before cross-sector ranking is treated as definitive, industry-specific applicability and scoring rules must be documented and tested. Within-sector quality ranking is preferred when verified sector mapping exists.

### 5.11 Fundamental dashboard

For each stock, display:
- Latest available as-of date.
- Financial period end and publication date.
- Revenue growth.
- Net-profit growth.
- Operating margin.
- CFO and FCF.
- Debt/equity.
- ROE and ROCE.
- Capex growth.
- Order-book growth, if applicable.
- Promoter holding/change where verified.
- Fundamental score and component scores.
- Score coverage and status.
- Piotroski F-score and availability status.
- Source and verification details.

Allow filters for sector, score status, quality score and reporting period. A selected stock should link back to its Phase 4 RS/sector discovery details.

### 5.12 Why Phase 5 is last

Fundamentals are important, but the project first needs reliable identities, prices, market context, sector leadership and stock discovery. Putting fundamentals last ensures that a company is evaluated in the context of the market and its relative performance, while the point-in-time method prevents future financial results from contaminating historical research.

### 5.13 Phase 5 outputs

- Point-in-time fundamental observation history.
- Seven component scores.
- Fundamental quality score and coverage.
- Piotroski F-score where complete.
- Sector-aware quality ranking where mappings are verified.
- Fundamental quality dashboard.
- Research alerts when verified financial quality or disclosed company events improve.

---

## 5. Interactive dashboard — final user experience

The dashboard is intended to be the main interface for the five phases.

### Main navigation

1. **Market Overview** — regime, broad indices, trend and breadth.
2. **Sector Rotation** — outperforming/underperforming sectors, RS horizons, rotation, breadth and concentration.
3. **Stock Discovery**
   - Tab 1: Sector-led stock ranking with 1W/2W/3W/1M/3M RS and acceleration.
   - Tab 2: Independent weekly and monthly RS zero-line crossovers with sector and exchange.
4. **Fundamental Quality** — financial metrics, score, coverage and Piotroski.
5. **Stock Detail** — one security's price, RS, sector and fundamental history.

### Interactive controls

- Exchange: NSE, BSE or both.
- Sector / industry / theme, where verified.
- RS horizon selector.
- Sort ascending/descending by RS or score.
- Search by symbol/company.
- Date/as-of selector.
- Weekly/monthly crossover filters.
- Fundamental score status and coverage filters.
- Click a sector to open its constituent stock ranking.
- Click a stock to open its historical detail and fundamentals.

### Data integrity in the dashboard

Every table should make unavailable data visible. The interface should distinguish:
- Actual zero from missing.
- Verified from pending.
- Complete from provisional.
- Current data from historical point-in-time data.
- NSE listing from BSE listing.
- Confirmed completed-period crossover from an in-progress period.

No illustrative or synthetic values should appear as if they were real market data.

---

## 6. Automation and operating sequence

The intended daily/weekly operating sequence is:

1. Run tests.
2. Retrieve permitted exchange/index EOD sources.
3. Validate file dates, identifiers and schema.
4. Normalize and append verified data.
5. Update source manifest and coverage.
6. Calculate market environment.
7. Calculate sector/index RS and rotation.
8. Calculate sector breadth and concentration where inputs exist.
9. Build sector-led stock rankings and RS acceleration.
10. Build weekly/monthly zero-line crossover outputs only after the relevant period is complete.
11. Refresh fundamental history only when new verified company filings/results become available.
12. Generate a deduplicated research-alert feed.
13. Refresh dashboard data and export files.

Weekly and monthly scans should run after a verified period boundary. Fundamental updates are event-driven by publication of new results/filings, not fabricated daily changes.

The existing GitHub Actions workflow and data artifacts need to provide a durable, permitted path for normalized history. GitHub-hosted runners are ephemeral. A Parquet file created in one workflow run is not automatically present in a later run unless it is explicitly transferred or stored. Raw archives and large Parquet datasets should not be committed indiscriminately to Git. The project must use a simple, authorized persistence/transfer route before claiming the daily stock calculations are continuously populated.

---

## 7. Methodology governance and change control

The system must retain:
- Raw input observations.
- Source identity and file hashes.
- Calculation date and as-of date.
- Calculation version.
- Component scores and weights.
- Coverage and verification status.
- Classification output.
- Any override or manual correction with source and reason.

Any change to a formula, threshold, benchmark, horizon, score weight, universe or classification rule must be documented with:
1. Previous rule.
2. New rule.
3. Reason for the change.
4. Expected effect.
5. Test/backtest evidence.
6. Date and calculation version from which it applies.

Do not silently rewrite historical results when a methodology changes. Preserve versioned outputs or a reproducible configuration so the user can distinguish old and new calculations.

V1 weights and thresholds are transparent starting points, not immutable truths. They should be reviewed after 6–12 months of observations and historical testing across bullish, bearish and range-bound markets. A change should be made because evidence shows the existing rule is deficient, not merely because a different score looks attractive.

---

## 8. What is implemented, what is designed, and what remains unverified

The project must report status honestly.

### Existing repository foundation

- Legacy NSE daily data and index history exist.
- Existing sector/index calculations and dashboard components exist.
- Existing outputs/contracts are intended to remain backward-compatible.

### V1 code and documentation added on the feature branch

- Five-phase architecture and methodology documentation.
- Exchange-aware data foundation/import validation.
- Market environment calculations.
- Historical index/sector rotation and participation logic.
- Stock RS calculation and weekly/monthly scan logic.
- Technical research calculations from the earlier broad design.
- Point-in-time fundamental score calculation and Piotroski logic.
- Interactive HTML pages for market overview, sector rotation, stock discovery and fundamental quality.
- Regression tests for calculation logic and data integrity.

The repository includes code paths for these features, but their presence does not prove they are populated with complete verified real-world inputs.

### Historical NSE/BSE EOD connection

A combined historical EOD ingestion path and GitHub Actions backfill workflow were added to the feature branch. The workflow run recorded in the project notes was still in progress at the last check:
- Latest controlled backfill attempt: Run ID `48794368502`, Job ID `150015503382`.
- The earlier attempt `48788893372` was superseded after a legacy NSE traded-quantity header was found and corrected.
- Test step passed.
- Historical download/build step was still running.
- Exchange-coverage verification and artifact upload had not yet completed.

Therefore, do not state that the full historical Parquet build succeeded until the workflow completes and both NSE and BSE verification steps pass.

### Important unresolved dependencies

1. **Canonical price store:** `scripts/build_verified_security_price_store.py` now bridges the combined `data/processed/eod_prices.parquet` input to the canonical `data/normalized/security_prices.parquet` contract. It requires an effective-dated verified security master and matches only exact exchange security code or exact ISIN; symbol-only records are quarantined. The bridge is implemented and tested, but cannot produce a populated canonical store until the verified master is supplied.
2. **Verified security master:** a candidate list or exchange file is not automatically a verified identity master. Effective dates and listing identities still require authoritative validation.
3. **BSE and NSE historical coverage:** confirm actual report dates, row counts, source manifests, duplicates and date coverage from the completed backfill artifact.
4. **Trading calendar:** weekly/monthly completion needs a verified calendar through the evaluated period boundary.
5. **Classifications:** verified effective-dated sector/industry/theme mappings are required for sector-led stock discovery. A BSE four-level classification connector is now implemented; its full API enrichment run and coverage of NSE-only securities still require validation.
6. **Sector constituents and weights:** verified effective-dated membership and weights are required for breadth and top-five concentration.
7. **Corporate actions:** raw exchange EOD prices are now explicitly labelled UNADJUSTED; no adjustment factors are inferred. Adjusted histories require verified corporate-action factors. Long-horizon results must retain an unadjusted-price risk flag until then.
8. **Fundamental observations:** the scoring engine exists, but verified point-in-time financial observations must be supplied/ingested. No populated fundamental ranking should be claimed until then.
9. **Dashboard data publishing:** the feature-branch workflow is configured to commit compact verified reference files and dashboard-ready CSV snapshots after a successful run. The first successful end-to-end publication is still pending.
10. **Persistence between GitHub Actions runs:** raw EOD and Parquet are retained as a 90-day Actions artifact; compact dashboard snapshots are configured for feature-branch commits. The first artifact and snapshot publication must be verified, and long-term raw-price retention/incremental refresh still needs operational validation.

### Acceptance criteria before calling V1 operational

- Both NSE and BSE EOD histories are imported and independently verified.
- Every price row used in calculations resolves to a verified effective-dated Main Board listing.
- Nifty 500 daily history covers each required calculation endpoint.
- Weekly/monthly scans use a complete verified calendar and only completed periods.
- Sector mapping and constituent membership are effective-dated and sourced.
- Missing data remains unavailable; no silent fills or fabricated values.
- Phase 4 displays exactly the two agreed views.
- Phase 5 uses only published-by-as-of verified financial observations.
- Dashboard filters, sorting, drill-down and history views operate on actual generated data.
- Regression tests pass on the feature branch.
- The complete data-to-dashboard workflow is verified end to end.

---

## 9. Final project definition — what success looks like

The completed system should let the user open one dashboard and work through this sequence:

1. **Understand the market:** Is Nifty 500 supportive, neutral or weak? Is breadth confirming the market move?
2. **Find sector leadership:** Which sectors outperform Nifty 500 over 1/3/6/12 months? Is participation broad or concentrated?
3. **Find the strongest stocks in those sectors:** rank all eligible constituents strongest to weakest and see 1W/2W/3W/1M/3M RS acceleration.
4. **Find early independent leaders:** identify stocks crossing the RS zero line on completed weekly or monthly periods, even when their sector has not yet turned strong.
5. **Validate the business:** inspect growth, profitability, cash flow, debt, capital efficiency, expansion and order-book evidence using only information public by the selected date.
6. **Track change:** retain daily/weekly/monthly history, identify improving/deteriorating conditions, and review research alerts.

The project's central principle is:

**Reliable data → market context → sector leadership → stock leadership → fundamental validation → interactive decision-support dashboard.**

This is the complete five-phase system. The dashboard is the interface; the five phases are the analytical engine. The system is successful when it produces transparent, reproducible, point-in-time research from verified NSE/BSE data and clearly distinguishes confirmed evidence from incomplete or unavailable inputs.

### Implementation updates — 11 December 2026

The following implementation work was completed on `codex/five-stage-v1` after the initial methodology document:

- Added the exact legacy NSE header alias `TTL_TRD_QNTY` and a regression test for that bhavcopy format.
- Extended daily stock RS horizons to 5, 10, 15, 21, 30, 60, 63 and 123 sessions so the Phase 4 views can report the agreed 1W/2W/3W/1M/3M periods while retaining the original 5D/30D/60D/123D calculations.
- Implemented `scripts/phase4_discovery_views.py` and the two-view dashboard:
  1. sector-led ranking of all verified Main Board constituents in sectors with positive 1M and 3M RS versus Nifty 500, with RS acceleration for each requested horizon;
  2. independent completed weekly and monthly upward zero-line crossover events across the full eligible universe.
- Deduplicated dual-listed companies in the presentation layer when a common verified SECURITY_ID is available, while retaining exchange listing detail.
- Added `scripts/build_verified_security_price_store.py` to reconcile raw EOD observations into the canonical price schema using exact exchange code or ISIN only. Unmatched, conflicting, ambiguous and legacy symbol-only rows are quarantined.
- Expanded Phase 5 output to retain raw financial metrics, explicit currency/unit and standalone/consolidated basis. The scoring engine and operational readiness gate now reject unsupported or missing reporting bases.
- Added blank reference templates for fundamental observations, verified security classification and group-to-benchmark mapping. Blank templates are not treated as production data.
- Updated the daily workflow definition to call the unified Phase 4 pipeline, and changed dashboard data paths to the active feature branch. The production workflow remains gated to `main`; no merge, deployment or Sheets sync was performed.
- Added tests for Phase 4 acceleration/crossover logic, dual-listing handling and verified price-store reconciliation.

The first controlled NSE+BSE EOD run exposed a real archive-calendar issue: an NSE request for 15 January returned the 14 January file. The pipeline rejected the embedded-date mismatch. The 2026 official exchange calendar was then added, including the 15 January holiday and the 8 November Muhurat special session. The backfill now skips verified holidays, explicitly attempts special sessions, records unresolved dates as UNKNOWN, and uses parallel downloads with retry handling.

The canonical price-store bridge now requires exact exchange-code matching (with ISIN conflict checking) or exact ISIN fallback only when the exchange code is absent. It also requires active, verified Main Board master rows and preserves source-file hashes. The new BSE classification connector validates active code+ISIN pairs against BSE's active-scrip API, retrieves the four-level classification, and creates a reviewed crosswalk to available Nifty sector indices. Direct mappings can be used for sector-led discovery; broad/approximate mappings remain provisional.

The latest completed full Python test run on the corrected classification implementation passed, and synthetic cross-stage validation passed on recent commits. The updated full historical workflow, including classification enrichment and dashboard snapshot publication, is still awaiting completion. Until its raw exchange coverage, reference build, canonical store, calendar completeness, classification coverage and artifact upload all pass, no real-data coverage or populated stock discovery should be claimed. Verified index-membership/weights for breadth and concentration, point-in-time fundamental observations, and corporate-action adjustment factors remain outstanding data dependencies.

### Data-connection implementation updates — 11 December 2026

- Added `data/reference/exchange_holidays.csv` with the 2026 NSE/BSE equity holiday schedule and the Muhurat special session. The schedule is source-linked to NSE circulars and BSE notices.
- Changed calendar construction to distinguish verified OPEN/SPECIAL_OPEN sessions, verified HOLIDAY dates and unresolved UNKNOWN dates. A verified holiday can close a week/month without fabricating a price; an UNKNOWN weekday prevents the period from being treated as complete.
- Changed weekly/monthly stock RS scans to emit completed periods only. Missing calendar dates break the sequence; they cannot create a zero-line crossover.
- Parallelized historical EOD downloads with per-thread exchange sessions, retry handling and cache-control headers.
- Added `scripts/build_verified_classifications.py`. It validates the BSE active listing by exact BSE code+ISIN, then verifies the same pair in the BSE company metadata response before promoting the official four-level classification. It produces company classification, a direct sector-index mapping file, provisional/unmapped labels, quarantine and source manifests.
- The sector crosswalk is deliberately one-to-one at the benchmark level. Approximate mappings such as Power-to-Energy or Construction-to-Infrastructure remain PROVISIONAL and are excluded from the verified sector-led ranking.
- The historical workflow now runs the connected data chain, uploads the complete package as a 90-day artifact, and is configured to commit only compact reference and dashboard-ready CSV snapshots to the feature branch. Raw EOD and Parquet are not committed to Git.
- The workflow concurrency setting now allows a newer controlled build to replace an obsolete queued/running backfill.
