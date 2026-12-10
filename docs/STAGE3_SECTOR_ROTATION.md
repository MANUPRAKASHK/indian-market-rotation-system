# Stage 3 — Historical Sector and Index Rotation

## Scope and compatibility

Stage 3 is additive. The existing `scripts/sector_rotation.py`,
`data/sector_rotation.csv`, its Excel export, and their dashboard/Google Sheets
consumers retain their existing behavior and schema. Stage 3 writes:

- `data/sector_index_rotation_history.csv`: historical index-level returns and
  relative strength against Nifty 500.
- `data/sector_participation_history.csv`: sector/index breadth, DMA
  participation, leadership concentration, and explicit data availability.
- `dashboard/sector-rotation-stage3.html`: a separate historical view linked
  from the existing dashboard.

## Index-level methodology

Period labels use completed Nifty 500 session counts: 1M = 21 sessions, 3M =
63, 6M = 126, and 12M = 252. A return over H sessions requires H+1 closes.
Index and benchmark prices are taken on the same source session dates. The
session axis includes every date represented by the index source, even if its
Nifty 500 observation is missing, so a missing benchmark row cannot compress
later session shifts. No forward filling or alternate-date substitution is
used.

For index i, benchmark b, session t, and horizon H:

```text
index return % = (index close[t] / index close[t-H] - 1) * 100
benchmark return % = (Nifty 500 close[t] / Nifty 500 close[t-H] - 1) * 100
RS_H_PP = index return % - benchmark return %
```

RS improvement is the change in trailing 1M RS over the prior 21 benchmark
sessions: `RS_1M_CHANGE_1M_PP[t] = RS_1M_PP[t] - RS_1M_PP[t-21]`. Positive is
`IMPROVING`, negative is `DETERIORATING`, and zero is `UNCHANGED`. Rotation phase
uses 1M RS as short-term and 3M RS as medium-term; both must be available. An
exact zero on either axis is `NEUTRAL`; Nifty 500 is `NOT APPLICABLE` for phase
and ranking. The 1M RS rank is computed within each category; sector rank
includes Sector rows only. No composite score or unapproved weights were
introduced.

`CALCULATION_VERSION` is written on every row. The output is deterministically
recomputed from the full `index_master.csv` on each workflow run, preserving
all available source history.

## Breadth, participation, and leadership

`scripts/sector_participation.py` accepts normalized prices, verified,
effective-dated membership, and a verified exchange calendar. Price records
must have verified security/listing identities and a valid `MAIN_BOARD` or
`SME` segment. A member is eligible only when its membership interval covers
the observation date and it has actual positive closes for every scheduled
exchange session in the relevant window, including an exact-date close. No
forward-filled or stale closes are used. Eligible counts are reported
separately for each DMA denominator; incomplete group coverage is labelled
`PARTIAL`.

Leadership concentration is the top-five share of positive weighted 1M
constituent return contributions. It requires verified point-in-time weights
and at least 22 actual closes through the observation date. Missing or
non-positive contribution totals remain unavailable.

The current repository has no rows in `config/index_constituents.csv` or
`data/reference/security_industry_mapping.csv`, no verified membership file,
no trading calendar, and no normalized exchange-aware security-price store.
The generated participation history therefore emits `NOT AVAILABLE` and a
reason for the benchmark and captured sector indices. The calculation helper
accepts verified future inputs; it does not infer mappings or listing segments
from symbols/series or combine duplicate exchange listings.

## Current data limits

At the current 26-session index history, 1M index return/RS can be calculated
where exact index endpoints exist. 3M, 6M, and 12M are unavailable. RS direction
needs both current and prior 1M RS and therefore at least 43 source session
dates; it is unavailable in the current data. If an index date exists without a
Nifty 500 close, the date remains in the session axis and RS values on that date
are unavailable; later windows do not compress that missing slot. Dates missing
from every source index row cannot be detected without a verified calendar.
Breadth needs verified membership, calendar, listing identity/segment, and
complete price windows; it is not a zero-breadth result.

## Invocation

The production workflow runs both modules after the existing calculations:

```text
python scripts/sector_rotation_history.py
python scripts/sector_participation.py
```

Both scripts accept input/output path arguments. Test-only CI remains separate
and does not execute market-data collection.
