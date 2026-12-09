# Phase 4 – Fundamental Research and Scoring (V1)

Status: initial schema, transparent scoring engine and tests added. Automated company-data ingestion and full-universe validation are not yet complete.

## Scope

Evaluate fundamental growth, profitability, cash-flow quality, leverage, order-book visibility and capacity investment for NSE Main Board and SME securities. Keep these as separate board categories. BSE is deferred. Use free public information only.

Fundamental quality and technical setup remain separate dimensions. Do not collapse them into one opaque score. The dashboard can later show a combined view with two independent scores and a clear intersection filter.

## V1 input data contract

One record per ISIN, period type and period end. Input file:
`data/fundamentals/fundamentals_input.csv`

Required fields:
- Identity: ISIN, SYMBOL, BOARD (MAIN_BOARD or SME)
- Period: PERIOD_TYPE (Q, FY or TTM), PERIOD_END\n- Statement metadata: STATEMENT_BASIS (CONSOLIDATED or STANDALONE), CURRENCY_UNIT (e.g. INR_CRORE)
- Financials: REVENUE, PAT, CFO, TOTAL_DEBT, TOTAL_EQUITY, ROCE_PCT
- Business visibility: ORDER_BOOK, CAPEX, CAPACITY_ADDITION
- Provenance: SOURCE_NAME, SOURCE_URL, REPORTED_DATE, VERIFICATION_STATUS

All financial amounts must use one consistent currency/unit per company and dataset (recommended INR crore). CURRENCY_UNIT is mandatory and preserved in outputs. STATEMENT_BASIS is mandatory; consolidated and standalone records are never mixed into one series. V1 should use consolidated where available, and explicitly mark standalone when consolidated is unavailable.

## Initial V1 score (100 points)

| Component | Weight | Measurement |
|---|---:|---|
| Revenue growth | 15 | YoY growth; 0 at/below zero, scales to full at +20% |
| PAT growth | 15 | YoY growth; 0 at/below zero, scales to full at +20% |
| CFO / PAT | 10 | Ratio; capped at 1.0 for full points |
| Positive operating cash flow | 10 | Positive CFO receives full points |
| ROCE | 15 | 0 at/below zero, scales to full at 20% |
| Debt / equity | 15 | Lower leverage receives higher points; thresholds documented in code |
| Order book / revenue | 10 | Full at 2x; partial at 0.5x and 1x |
| Capex / revenue | 5 | Full at 10%; partial at 5% |
| Capacity addition | 5 | Positive disclosed addition receives points |

The thresholds are V1 research heuristics, not universal industry standards. They must be reviewed by sector and business model before the score is used to compare unrelated industries.

## Scoring safeguards

- Missing values remain unavailable; they are not converted to zero.
- Score is normalized over observed components and reports DATA_COVERAGE_PCT. Less than 60% coverage is INSUFFICIENT_DATA.
- Non-VERIFIED sources are marked UNVERIFIED_SOURCE and should not be used as validated ranks.
- Growth compares same-period-type records roughly one year apart; no comparison across quarterly and annual records.
- A non-positive prior-year denominator yields unavailable growth rather than a misleading percentage.
- ISIN is the security identity; Main Board and SME remain separate.
- Every output retains source name, source URL, report date and verification status.
- Negative equity or duplicate period records fail validation for manual review.
- Quarterly and annual scores are separate period observations. Latest view chooses the latest period; a future dashboard should allow period-type filtering.

## Free source policy and collection workflow

Preferred source hierarchy:
1. NSE corporate filings / financial results and company announcements.
2. Company annual reports, investor presentations and exchange-filed investor material.
3. Official company website disclosures for order book, capacity and capex, with source date recorded.

The initial implementation deliberately accepts a normalized CSV instead of silently scraping websites or depending on paid APIs. NSE filing formats and company disclosures vary; automatic ingestion must be built as source-specific parsers with fixtures and provenance. Do not claim that all NSE company fundamentals are currently ingested.

## Outputs

- `fundamental_scores.csv`: period-level score and all component metrics.
- `latest_fundamental_scores.csv`: latest period per ISIN.
- Keep separate fundamental and technical candidate lists; later dashboard can show their intersection.

## Next work

1. Add source-specific free filing importers and statement-type/units metadata.
2. Add 3-year revenue/PAT CAGR, margin trends, net-debt/EBITDA, debt trend and cash-conversion history.
3. Add sector-aware thresholds and business-model exclusions (e.g. financial companies need different leverage/cash-flow treatment).
4. Validate quarterly/annual restatements, consolidated-vs-standalone, and fiscal-year alignment.
5. Add a fundamental dashboard and link via ISIN to technical discovery/RS.
6. Backtest score stability and sector-relative usefulness before operational ranking.

No automated live fundamentals feed, investment recommendation, or production deployment is claimed by this V1.


## Comparability safeguard update — 2026-12-09

Fundamental YoY comparisons are now grouped by ISIN, period type, board, statement basis and currency unit. Consolidated values are never compared with standalone values, and periods reported in different units are not compared. The input contract permits the same ISIN/period-end to have separate consolidated and standalone rows, while rejecting duplicates within the same basis/unit combination. The integration test suite includes a regression case for both mismatches.
