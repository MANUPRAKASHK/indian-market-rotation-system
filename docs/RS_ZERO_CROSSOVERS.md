# Weekly and monthly RS zero-line crossover scans

The Phase 1 scanner calculates weekly and monthly relative strength for each security against Nifty 500 and, when available, its selected verified secondary index.

## Calculation and safeguards

- RS for each completed candle is stock period return minus benchmark period return, in percentage points.
- Weekly bars use Friday week-ending buckets; monthly bars use calendar-month buckets.
- The newest resampled bucket is always excluded. Without an authoritative exchange holiday calendar, this is the conservative way to guarantee that an incomplete current week or month cannot trigger a signal.
- Secondary-index scans require an active VERIFIED_OFFICIAL membership with an explicit effective date. Undated snapshots are not activated.
- Missing history is status-coded and never treated as zero.

## Output

The output file is data/rs_zero_crossovers.csv, with one row per security, timeframe and available benchmark. CROSSOVER is BULLISH_ZERO_CROSS, BEARISH_ZERO_CROSS, NO_CROSSOVER or INSUFFICIENT_COMPLETED_CANDLES. SIGNAL_DATE is populated only for a crossover on the latest completed candle.

Run with scripts/rs_zero_crossovers.py using the Phase 1 unified stock master, historical Bhav data, index history and secondary benchmark mapping. The 150-session backfill seeds these scans but Phase 2's 2–3 year history is still required for longer-term technical discovery.
