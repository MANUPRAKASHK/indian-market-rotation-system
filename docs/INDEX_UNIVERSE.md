# Complete Index Universe — V1 Register

**Reference date:** 4 December 2026. Primary catalogue: NSE Indices official methodology and index-family pages.

## Initial register coverage

- 24 Nifty broad-market / market-cap / volatility reference indices.
- 34 Nifty sectoral indices.
- 51 Nifty thematic indices.
- 49 Nifty strategy / factor indices.
- 12 BSE cross-exchange reference candidates.

These are catalogue entries, not a claim that all are equally suitable for rotation scoring. Confirm exact official names, launch dates, index codes, methodology versions, status and history coverage against current factsheets before production ingestion.

## Primary vs secondary use

| Family | V1 use |
|---|---|
| Broad Market | Primary market regime and market-cap leadership |
| Sectoral | Primary sector rotation ranking |
| Thematic | Separate theme ranking; never blindly merge with sectors |
| Strategy | Secondary factor/style context |
| BSE | Cross-exchange validation and broader-market context |

## Rules

1. Do not treat index count as independent sectors; indices overlap.
2. Keep every official index visible in the full index leaderboard.
3. Build a separate consolidated industry leaderboard with overlap control.
4. Use Nifty 50 and Nifty 500 as core broad benchmarks; use Midcap 150, Smallcap 250 and Microcap 250 for segment comparisons.
5. Keep India VIX as a volatility/regime input, not an equity sector.
6. Treat Nifty Microcap 250 as one market-cap segment, not the project universe.
7. Newly launched indices carry actual inception dates and available-history flags. Never fabricate pre-launch history.
8. Preserve point-in-time constituents where available; otherwise flag survivorship bias.
9. BSE entries are reference candidates; verify exact current official nomenclature before use.
10. Do not scrape exchange websites unattended until access and reuse permissions are confirmed.

## Official sources

- NSE Indices methodology catalogue: https://www.niftyindices.com/resources/index-methodology
- Broad-market family: https://www.niftyindices.com/indices/equity/broad-based-indices
- Sectoral family: https://www.niftyindices.com/indices/equity/sectoral-indices
- Thematic family: https://www.niftyindices.com/indices/equity/thematic-indices
- Strategy family: https://www.niftyindices.com/indices/equity/strategy-indices
- NSE live indices: https://www.nseindia.com/market-data/live-market-indices
- BSE indices: https://www.bseindia.com/indices

The official equity-index methodology document available in this review is dated March 2026. Check for a later version and each index factsheet before production use.

## Next enrichment pass

For each row, populate official code, launch date, base date/value, PR/TR calculation type, constituent selection, weighting cap, rebalancing frequency, factsheet/methodology/constituents URLs, history start, last verified date and validation status.
