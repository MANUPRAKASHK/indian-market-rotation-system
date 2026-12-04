# Stock-to-Sector-to-Industry Mapping Master

## Purpose

Create a traceable, point-in-time mapping from each listed security to:
1. Its primary economic sector.
2. Its primary operating industry.
3. Any evidenced secondary industry exposures or custom themes.

This mapping supports the Indian Market Rotation System across NSE, BSE and SME securities. It is not restricted to Nifty Microcap 250 or to any single index.

## Files

- `data/reference/industry_taxonomy.csv`: canonical sector/industry IDs, definitions, inclusion/exclusion guidance and priority.
- `data/reference/security_industry_mapping.csv`: one row per security-to-primary-industry mapping, with optional secondary themes and evidence.
- `docs/INDUSTRY_MAPPING_RULES.md`: classification rules, confidence and review controls.

## Classification hierarchy

**Market → Market-cap segment → Official sector classification → Canonical primary industry → Secondary industry/theme tags → Security**

Keep the official exchange/index classification separate from our internal canonical taxonomy. A stock may belong to one primary operating industry and multiple evidenced secondary themes. Do not double-count it as multiple independent companies in breadth or market-cap aggregation.

## V1 priority custom baskets

The four previously agreed priority baskets are:
1. Aerospace Ancillary.
2. Semiconductor Ancillary.
3. Space Technology.
4. Industrial Water Technology.

These are custom research themes, not claims that NSE/BSE formally classify every tagged company in these categories. A company is included only when evidence supports a real product, service, contract, customer, qualification, facility or material business exposure.

## Data integrity

- Do not invent symbols, ISINs, BSE codes, business descriptions or classifications.
- Use official exchange security masters to verify security identifiers and listing/series status.
- Use official index constituent files only as evidence of index membership, not as the sole proof of a company's full operating industry.
- Use company annual reports, investor presentations, exchange filings, product catalogues and official contract/award disclosures to establish business activity.
- Record source URLs, publication/effective dates, confidence, verification status and effective dates.
- If information is missing, use the agreed data statuses. Leave unavailable fields blank/null; never infer a value from a company name alone.
- Do not assume that a company listed on both exchanges represents two separate companies. Use ISIN as the preferred cross-exchange identity key where available.
- Retain multiple share classes/series as distinct security records if needed, but link them to the same issuer identity.
- Keep historical mappings with effective-from/effective-to dates so future reclassifications do not rewrite past analysis.

## Current status

This initial build establishes the taxonomy and mapping schema. It deliberately does not populate guessed stock mappings. Verified security-level enrichment is the next data-ingestion task.
