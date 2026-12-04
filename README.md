# Indian Market Rotation & Emerging Industry Discovery System

An automated research platform for the Indian equity market. The system is designed to identify early sector/industry rotation, improving participation, emerging leaders and constructive consolidations—not merely rank already-extended indices.

## Scope

The system follows this hierarchy:

**Indian market → Market-cap segment → Sector → Industry → Individual stock**

It covers:
- Broad-market and market-cap indices, including Nifty 50, Nifty 100, Nifty 500, Midcap, Smallcap and Microcap segments.
- Official NSE/Nifty sectoral indices.
- Relevant thematic indices.
- Custom industry baskets where official indices do not adequately represent an emerging industry.
- Individual constituent stocks and potential leaders.

Nifty Microcap 250 is one market-cap segment within the wider system, not the project universe.

## V1 principles

1. Separate market regime, index/sector rotation, industry participation and stock selection.
2. Keep official index universes distinct from custom research baskets.
3. Track all available history; do not penalise new listings solely for having shorter histories.
4. Interpret relative strength (RS) together with absolute price trend, breadth, volume and consolidation structure.
5. Distinguish research rankings from actionable entry signals.
6. Preserve dated snapshots and methodology versions for audit and backtesting.
7. Record source provenance, data quality and limitations.
8. Start with freely accessible official EOD data; measure its reliability before considering paid subscriptions.
9. Never invent or silently substitute missing data. Show explicit data statuses and coverage.
10. Do not use unattended scraping of exchange websites unless permitted by the applicable terms or a licensed arrangement.

## Current build stage

**Stage 1 — Automated EOD data foundation.** A scheduled GitHub Actions workflow downloads the NSE CM-UDiFF equity bhav copy and NSE PR index pack, updates the historical master files, and exports daily workbooks. Manual file input remains available as a fallback. The pipeline is being validated progressively; successful downloads do not by themselves prove full universe coverage or long-term source reliability.

**Stage 2 — Index-level sector rotation V1.** The first calculation engine reads `data/index_master.csv` and creates 5/20/60-session absolute returns, relative strength versus Nifty 500, Leading/Improving/Weakening/Lagging phases, provisional sector scores, moving-average context and a broad-market regime view. Missing history is reported as `NOT AVAILABLE`. Sector breadth and stock-level leadership are later modules.

## Quick start

Install dependencies:

```bash
pip install -r requirements.txt
```

Normalize a downloaded NSE EOD file:

```bash
python scripts/normalize_nse_eod.py path/to/CM-UDiFF-bhavcopy.zip --out data/processed/nse_cm_eod.parquet
```

Run tests:

```bash
pytest -q
```

## Planned components

- Python ingestion, validation and calculation pipeline.
- DuckDB + Parquet historical store.
- YAML configuration for data sources, benchmarks, index families and scoring.
- GitHub Actions orchestration after source access and reliability validation.
- Free browser dashboard hosted on GitHub Pages; Excel exports remain available for deeper analysis.
- Daily EOD monitoring and weekly structural review.
- Historical testing and controlled calibration.

## Documentation

- [Project scope](docs/PROJECT_SCOPE.md)
- [V1 methodology](docs/METHODOLOGY_V1.md)
- [Data governance](docs/DATA_GOVERNANCE.md)
- [V1 data source strategy](docs/DATA_SOURCE_STRATEGY.md)
- [First EOD build](docs/FIRST_BUILD_EOD.md)
- [Roadmap](docs/ROADMAP.md)\n- [Google Sheets dashboard setup](docs/GOOGLE_SHEETS_SETUP.md)

## Important

This is a research and market-monitoring system, not investment advice or an automated order-execution system. Scores are provisional until tested. Exchange data access and reuse must comply with the relevant provider's terms and licensing.
