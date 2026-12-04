# Universe Taxonomy and Rotation Controls

## Analytical hierarchy
Market regime → Market-cap segment → Official sector → Thematic exposure → Custom industry → Individual security.

## Index families
- Broad market: benchmark and market-cap segmentation.
- Sectoral: official sector/industry group indices.
- Thematic: cross-sector investment themes.
- Strategy: factor, weighting, volatility, dividend, ESG, inverse, leverage or other strategy exposures.
- Exchange cross-check: selected BSE benchmarks and sector/theme indices.

## Overlap control
The index leaderboard may show overlapping indices side-by-side. The consolidated industry leaderboard must not count the same stock multiple times as if each index represented a separate industry.

For consolidated industry groups:
1. Define a canonical industry taxonomy.
2. Map each security to one primary industry and optional secondary themes.
3. Keep index membership weights as exposure metadata, not duplicate stock records.
4. Calculate industry baskets using a documented weighting scheme; compare equal-weight and float-adjusted alternatives.
5. Report overlap percentage and top-constituent concentration.
6. Keep parent/child indices distinct in index analytics, but group them appropriately in consolidated industry analysis.

## Status fields to add during validation
catalogue_status, index_code, launch_date, base_date, history_start, methodology_version, constituent_history_available, data_access_approved, last_verified_at.

## Production activation gate
A catalogue entry becomes a live scoring input only after its current official factsheet and methodology, stable identifier, launch date, history coverage, constituent data, access rights and overlap group have been verified.
