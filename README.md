# Indian Market Rotation & Stock Discovery System

A five-stage research platform for Indian equities. Its purpose is to identify improving markets, early sector rotation, emerging stock leaders and constructive technical setups—before they become extended.

## V1 universe and rules

- **Exchanges:** NSE and BSE.
- **Listing segment:** Main Board only. SME is excluded from V1 calculations.
- **Identity:** Separate exchange-specific listing IDs; link dual listings only with verified identity evidence.
- **Benchmark:** Nifty 500 for stock relative strength.
- **Stock RS horizons:** 5, 30, 60 and 123 completed sessions; Phase 4 acceleration views additionally compare 5, 10, 15, 21 and 63 sessions.
- **Technical analysis:** Daily, weekly and monthly views; completed candles only.
- **Data discipline:** No symbol-only identity matching, no stale-price filling, no mixing adjusted and unadjusted price histories, and no invented membership or fundamental values.

## The five project stages

| Stage | Purpose | Main outputs |
|---|---|---|
| 1. Data Foundation | NSE/BSE Main Board reference data, calendars and exchange-specific historical prices | Verified security master, normalized prices, source manifest, coverage and quarantine |
| 2. Market Overview | Nifty 500 market regime, broad-index trends and relative strength | `market_environment_history.csv`, market overview dashboard |
| 3. Sector & Thematic Rotation | Index/sector RS, rotation phases, momentum and participation | `sector_index_rotation_history.csv`, `sector_participation_history.csv`, `sector_rotation_scorecard_v2.csv` |
| 4. Stock Discovery | Exactly two views: sector-led ranking of all classified stocks in outperforming sectors; independent weekly and monthly upward RS zero-line crossovers across the eligible universe | `phase4_sector_led_stocks.csv`, `phase4_rs_zero_crossovers.csv` |
| 5. Fundamental Analysis | Point-in-time growth, profitability, cash flow, balance sheet, capital efficiency and order-book scoring | `fundamental_quality_history.csv`, quality ranks and research alerts |

## Dashboards

- [Market overview](dashboard/market-overview.html)
- [Sector and thematic rotation](dashboard/sector-rotation-stage3.html)
- [Stock discovery](dashboard/stock-discovery.html)
- [Fundamental quality](dashboard/fundamentals.html)
- [Existing market dashboard](dashboard/index.html)

## Current data-readiness note

The legacy NSE daily pipeline stores data in `data/bhav_master.csv` and index history in `data/index_master.csv`. That legacy history is reused for market overview and index rotation; it is not automatically treated as a verified exchange-aware stock price store.

The connected Stage 1 pipeline is:

1. `scripts/backfill_eod_parquet.py` downloads raw NSE and BSE EOD files, preserving original bytes and hashes. The 2026 official exchange calendar is in `data/reference/exchange_holidays.csv`; holidays are skipped, the Muhurat special session is explicitly attempted, and unverified missing weekdays remain UNKNOWN.
2. `scripts/build_verified_reference_data.py` builds an effective-dated NSE/BSE Main Board security master and a calendar containing OPEN, SPECIAL_OPEN, HOLIDAY and unresolved UNKNOWN dates.
3. `scripts/build_verified_security_price_store.py` maps EOD rows to that master only by exact exchange security code, with ISIN conflict checking, or by exact ISIN only when the exchange code is absent. Symbol-only matches are quarantined. Raw exchange prices are explicitly UNADJUSTED; no corporate-action adjustment is inferred.
4. `scripts/build_verified_classifications.py` validates active BSE code+ISIN pairs against the official BSE active-scrip API, with a fallback to the already verified official BSE SCRIP.ZIP security master if the web API returns HTTP 403. It obtains the four-level BSE company classification and creates a separate sector-index crosswalk. Only direct, verified sector-index matches are used for Phase 4 ranking; approximate mappings remain provisional and are listed separately.

The canonical price store is `data/normalized/security_prices.parquet`. The fundamental input template is `data/reference/fundamental_observations_template.csv`; every observation must state publication date, source, currency/unit and standalone or consolidated basis. The blank security-master and classification templates are examples only; generated verified files are separate and are never inferred from blank templates.

The feature-branch EOD workflow retains raw files, Parquet and manifests as a 90-day Actions artifact. It commits only compact reference and dashboard-ready CSV snapshots to `codex/five-stage-v1`, so the HTML dashboards can read the feature-branch data without committing the large raw price store. It does not merge to `main`, deploy or sync Google Sheets.

The system fails closed when either exchange is missing, when calendar dates remain unresolved, or when identity matching is ambiguous. Index history is separately backfilled from NSE PR archives to support the full 252-session rotation window. Sector breadth uses the latest official NSE constituent snapshot matched by ISIN to verified Main Board listings; historical reconstitution dates are not inferred, so breadth history begins only when verified membership snapshots are accumulated. Point-in-time financial observations remain an input dependency; Phase 5 scoring is not considered populated until official results are loaded and publication dates verified.

Missing data is shown as unavailable rather than fabricated. A successful synthetic test validates calculation logic, not real-market data coverage.

## Run locally

Install dependencies:

```bash
pip install -r requirements.txt
```

Run the test suite:

```bash
python -m pytest -q
```

Evaluate available data and phase permissions:

```bash
python scripts/operational_readiness.py --report reports/operational_readiness.json
```

Run the calculation modules when their required inputs are present:

```bash
python scripts/backfill_eod_parquet.py --start 2026-01-01 --end 2026-12-10
python scripts/build_verified_reference_data.py
python scripts/build_verified_security_price_store.py
python scripts/build_verified_classifications.py
python scripts/backfill_index_history.py --start 2025-11-01 --end 2026-12-10 --min-sessions 253
python scripts/build_verified_index_membership.py
python scripts/operational_readiness.py --report reports/operational_readiness.json
python scripts/market_environment.py
python scripts/sector_rotation.py
python scripts/sector_rotation_history.py
python scripts/sector_participation.py
python scripts/sector_rotation_v2.py
# Run Phase 4 only when readiness permits:
python scripts/stock_discovery.py
python scripts/fundamentals.py
python scripts/research_alerts.py
```

## Documentation

- [Complete project history and detailed five-phase methodology](docs/PROJECT_HISTORY_AND_DETAILED_METHODOLOGY.md)
- [Project scope](docs/PROJECT_SCOPE.md)
- [V1 methodology](docs/METHODOLOGY_V1.md)
- [Integrated V1 implementation notes](docs/IMPLEMENTATION_V1.md)
- [Operational readiness](docs/OPERATIONAL_READINESS.md)
- [Data governance](docs/DATA_GOVERNANCE.md)
- [Data source strategy](docs/DATA_SOURCE_STRATEGY.md)
- [Roadmap](docs/ROADMAP.md)

## Important

This is a research and market-monitoring system, not an investment adviser or automated order-execution system. Scores are research aids and require validation. Exchange data access and reuse must comply with applicable provider terms and licensing.
