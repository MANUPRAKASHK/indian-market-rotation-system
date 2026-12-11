# Indian Market Rotation & Stock Discovery System

A five-stage research platform for Indian equities. Its purpose is to identify improving markets, early sector rotation, emerging stock leaders and constructive technical setups—before they become extended.

## V1 universe and rules

- **Exchanges:** NSE and BSE.
- **Listing segment:** Main Board only. SME is excluded from V1 calculations.
- **Identity:** Separate exchange-specific listing IDs; link dual listings only with verified identity evidence.
- **Benchmark:** Nifty 500 for stock relative strength.
- **Stock RS horizons:** 5, 30, 60 and 123 completed sessions.
- **Technical analysis:** Daily, weekly and monthly views; completed candles only.
- **Data discipline:** No symbol-only identity matching, no stale-price filling, no mixing adjusted and unadjusted price histories, and no invented membership or fundamental values.

## The five project stages

| Stage | Purpose | Main outputs |
|---|---|---|
| 1. Data Foundation | NSE/BSE Main Board reference data, calendars and exchange-specific historical prices | Verified security master, normalized prices, source manifest, coverage and quarantine |
| 2. Market Overview | Nifty 500 market regime, broad-index trends and relative strength | `market_environment_history.csv`, market overview dashboard |
| 3. Sector & Thematic Rotation | Index/sector RS, rotation phases, momentum and participation | `sector_index_rotation_history.csv`, `sector_participation_history.csv`, `sector_rotation_scorecard_v2.csv` |
| 4. Stock Discovery | Daily/weekly/monthly RS crossovers, technical patterns, consolidation and breakout preparation | `stock_rs_*_history.csv`, `stock_discovery_history.csv`, research alerts |
| 5. Fundamental Analysis | Point-in-time growth, profitability, cash flow, balance sheet, capital efficiency and order-book scoring | `fundamental_quality_history.csv`, quality ranks and research alerts |

## Dashboards

- [Market overview](dashboard/market-overview.html)
- [Sector and thematic rotation](dashboard/sector-rotation-stage3.html)
- [Stock discovery](dashboard/stock-discovery.html)
- [Fundamental quality](dashboard/fundamentals.html)
- [Existing market dashboard](dashboard/index.html)

## Current data-readiness note

The legacy NSE daily pipeline stores data in `data/bhav_master.csv` and index history in `data/index_master.csv`. That legacy history is reused for market overview and index rotation; it is not automatically treated as a verified exchange-aware stock price store.

Stock discovery and fundamental scoring require verified Main Board security identities and their corresponding inputs. The Stage 1 bridge `scripts/build_verified_security_price_store.py` maps raw EOD rows only by exact exchange security code or exact ISIN against effective-dated verified master rows; symbol-only rows remain quarantined. Fundamental input should be prepared from `data/reference/fundamental_observations_template.csv`; every observation must state its currency/unit and standalone or consolidated basis. Populate `security_master_template.csv`, `verified_security_classification_template.csv`, and `group_benchmark_mapping_template.csv` only from verified, sourced records with effective dates. The blank templates are not treated as production data. The normalized price store is `data/normalized/security_prices.parquet`. BSE history, verified NSE/BSE Main Board security-master coverage, effective-dated calendars and point-in-time fundamentals must be present before those outputs can be described as fully populated. Index constituent breadth remains unavailable until verified, effective-dated membership data is supplied.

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
python scripts/market_environment.py
python scripts/sector_rotation_history.py
python scripts/sector_participation.py
python scripts/sector_rotation_v2.py
# After the official EOD Parquet and verified security master are available:
python scripts/build_verified_security_price_store.py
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
