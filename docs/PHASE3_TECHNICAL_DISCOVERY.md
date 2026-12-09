# Phase 3 – Technical Discovery

Status: daily indicators, breakout proximity, weekly EMA20 pullback, MA compression and multi-horizon base/contraction candidate scans implemented with passing unit tests. Full-universe execution, additional pattern families and historical validation remain outstanding.
Branch: `phase3/technical-discovery`
Base: `phase2/historical-data-expansion`
Universe: NSE Main Board and SME, maintained as separate categories. BSE remains deferred.
Data policy: free sources only. Phase 2 history is the intended source of daily and completed-week OHLCV. No paid charting or market-data dependency.

## Objective

Find technically improving securities early in a developing move. Prefer candidates that are tightening, building a base, pulling back constructively, or approaching a breakout trigger. Do not rank an already extended move as an early setup merely because it has a strong recent return.

Phase 3 produces transparent pattern candidates and measurements, not buy/sell recommendations. A security may qualify for multiple scans at once.

## Scan families

1. **52-week high and breakout proximity**
   - Calculate the rolling 252-session high using data available before the signal session.
   - Separate: new closing high, intraday high breakout, and near-high watchlist.
   - Near-high distance bands are configurable; initial display bands: 0–3%, 3–5%, and 5–10% below the prior high.
   - Exclude the current bar from the reference high to avoid self-comparison. Report breakout volume relative to its trailing average.

2. **Weekly 20 EMA pullback**
   - Calculate weekly EMA20 only from completed weekly candles.
   - Identify price approaching, touching, or reclaiming the EMA20; retain separate wick-touch and closing-price conditions.
   - Show distance from EMA20, candle range, and whether the weekly trend structure is rising, flat, or falling.
   - Initial proximity band: within 3% of weekly EMA20; configurable.

3. **Trend and moving-average structure**
   - Calculate daily EMA20/50/200 and weekly EMA20/50.
   - Display close versus each average, average slope, and ordering/alignment.
   - Detect MA compression when selected averages cluster within a configurable percentage band (initial reference: 3%).
   - Do not make a single MA template a universal hard filter; early bases and new listings can be missed by rigid trend gates.

4. **Consolidation and volatility contraction**
   - Use weekly closing prices to define the principal consolidation zone.
   - Use weekly highs/lows to measure full range, volatility, rejection and true extremes.
   - Evaluate 26-, 52-, 78- and 104-week windows where sufficient history exists.
   - Report base duration, zone width, drawdown from base high, range/ATR contraction, volume trend, and higher-low/similar-high structure.
   - Retain long flat bases of 2+ years as a distinct candidate class; do not require a recent 52-week breakout.

5. **Basic VCP-style candidate**
   - Look for successive contractions with decreasing price-range amplitude.
   - Prefer lower volume during contractions, higher lows and similar/controlled highs.
   - Report each contraction's depth and duration, range contraction, and volume contraction separately.
   - Do not label a pattern confirmed VCP from a single numerical threshold. Use a transparent candidate score and retain the measured evidence.
   - Keep the first implementation broad/basic rather than proliferating named VCP variants.

6. **Flag and cup-with-handle candidates**
   - Use deterministic OHLCV proxies: prior advance, pullback depth/duration, range tightening, volume behaviour and pivot structure.
   - Label these as algorithmic candidates, not visually confirmed chart patterns.
   - Store the exact conditions that caused each candidate to qualify.

7. **Early-stage and extension assessment**
   - Distinguish base-building, tightening, near-trigger, breakout, and extended stages.
   - Measure percentage distance from the relevant pivot/trigger and from daily/weekly EMA20.
   - Show recent 20-session and 60-session price advance so a strong but extended stock is not presented as an early entry.
   - Do not force a candidate into a stage if the required history is missing.

## History-aware treatment

- Under 3 months: price discovery; do not penalize for missing long lookbacks.
- 3–6 months: early base formation; use only available history.
- 6–12 months: emerging consolidation; show shorter-window metrics.
- 1–2 years: developing/established base with available 26/52/78-week windows.
- Over 2 years: full 26/52/78/104-week analysis where data exists.
- Missing history is shown as unavailable, never converted to zero or treated as a negative pattern score.

## Data integrity and corporate actions

- Use completed daily sessions for daily scans and completed weekly candles for weekly scans.
- Never use future bars in rolling highs, pivots, patterns, or backtests.
- Do not interpolate missing OHLCV.
- Use adjusted prices only where corporate-action terms and adjustment factors are verified. Until then, flag affected symbols/windows and suppress signals that could be distorted by an unadjusted split/bonus or other capital event.
- Keep ISIN as the security identity; do not fuzzy-merge symbols. Keep Main Board and SME separate.
- Display liquidity/turnover measures for manual review; do not silently impose a liquidity exclusion filter.

## Output contract

Each candidate record should include:
- As-of date, symbol, company/security identity, ISIN, series and board category.
- Scan name, timeframe, candidate stage and qualification status.
- Relevant pivot/trigger, percentage distance to trigger, base high/low and duration.
- EMA values/distances/slopes where relevant.
- Range/ATR contraction, volume contraction/relative volume, drawdown and advance metrics where relevant.
- Data coverage, missing-history flags, corporate-action warning and source status.
- A concise human-readable explanation of the exact qualifying conditions.

A stock may appear in several scan results. Keep scan-specific rows and provide a consolidated security view in the dashboard.

## Implementation sequence

1. Confirm Phase 2 output schemas and data coverage; use synthetic fixtures while the full backfill is running.
2. Build reusable daily/weekly indicators and data-quality gates.
3. Implement breakout proximity and weekly EMA20 pullback scans.
4. Implement consolidation, long-base and basic VCP candidate detection.
5. Implement flag/cup-with-handle heuristic candidates and extension assessment.
6. Add tests for look-ahead prevention, incomplete weeks, missing history, corporate-action flags, and Main Board/SME identity.
7. Produce candidate CSVs and a dashboard view with independent filters/sorting.
8. Validate on historical examples and multiple market regimes before treating any scan as operational.

## Acceptance gates

- Unit tests pass for every scan and indicator.
- Completed-candle and no-look-ahead tests pass.
- Missing history and corporate-action uncertainty are visible and do not create false signals.
- Pattern outputs explain their qualifying measurements.
- Historical validation covers rising, falling and sideways market periods.
- Full-universe outputs reconcile to the NSE stock master, with Main Board and SME separate.
- No Phase 3 merge or production deployment until the user reviews and explicitly approves.

## Not yet complete

This file is the Phase 3 specification only. No technical scan code, candidate output, dashboard integration, or historical performance validation is claimed yet.


## Added candidate heuristics — 2026-12-09

The integrated development branch now adds a latest-completed-week candidate output, `weekly_pattern_candidates.csv`, with three transparent heuristic families:

- **VCP-style contraction:** three successive four-week segments; range widths must narrow, the third segment must remain compact, segment lows must not undercut the first segment, and average volume must decline.
- **Flag/pause:** a 12-week impulse advance followed by a six-week compact pause, with bounded pullback and lower average volume.
- **Cup-with-handle:** a 40-week numerical proxy with a 12–35% cup depth, right rim within 10% of the left rim, a handle pullback no greater than 15%, and lower handle volume.

These rules are deliberately conservative starting proxies and do not visually confirm chart patterns. The CSV includes the measured inputs and continues to label prices `UNVERIFIED_RAW_PRICES`. Do not use these candidates as actionable signals until corporate-action adjustment, full-universe execution and historical validation are complete.
