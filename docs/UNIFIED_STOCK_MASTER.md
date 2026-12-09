# Unified Stock Master — Phase 1

## Purpose

Create one canonical record per listed equity security across NSE and BSE, including Main Board and SME. The preferred cross-exchange key is ISIN. NSE symbols, NSE series, BSE scrip codes and BSE security IDs remain separate exchange identifiers.

## Files

- Builder: `scripts/build_stock_master.py`
- Output: `data/reference/unified_stock_master.csv`
- Existing classification evidence: `data/reference/security_industry_mapping.csv`
- Taxonomy: `data/reference/industry_taxonomy.csv`

## Exchange and segment design

The builder accepts four separate downloaded exchange registers:

| Input | Exchange | Segment |
|---|---|---|
| NSE equity securities list | NSE | MAIN_BOARD |
| NSE SME securities list | NSE | SME |
| BSE Main Board equity list | BSE | MAIN_BOARD |
| BSE SME equity list | BSE | SME |

NSE publishes separate current-trading CSV lists for Equity and SME. The official securities-available-for-trading page is https://www.nseindia.com/static/market-data/securities-available-for-trading. The files are linked there as “Securities available for Equity segment” and “Securities available for trading in SME”.

BSE documents a standardised security master named `BSE_EQ_SCRIP_DDMMYYYY.csv`. Its documented fields include Scrip Code, Instrument Code, Group Name, Scrip Name, ISIN CODE and Security Type Flag. The builder recognises these headers and retains only rows marked EQ/EQUITY when the type flag is present. See the [BSE standardised security master format](https://www.bseindia.com/markets/MarketInfo/DownloadAttach.aspx?attachedId=e99e2ca5-95d7-4173-83da-7774412bbb2d&id=20220531-44).\n\nBSE Main Board and SME classification still must come from a verified segment-specific listing source. Do not infer SME/Main Board from the BSE group name. Until an official segment-separated SME register is validated, keep the BSE SME input empty rather than misclassifying securities. BSE input files are accepted as downloaded CSVs; unattended retrieval remains disabled pending source and access review.

## Build command

The builder is currently a standalone Phase 1 utility. It is not wired into the daily EOD workflow until real exchange files have passed schema and coverage validation.



Download the four current exchange lists from their official exchange pages, save them locally, then run:

```bash
python scripts/build_stock_master.py \
  --nse-mainboard path/to/EQUITY_L.csv \
  --nse-sme path/to/SME_EQUITY_L.csv \
  --bse-mainboard path/to/bse_mainboard.csv \
  --bse-sme path/to/bse_sme.csv \
  --as-of-date YYYY-MM-DD
```

At least one input is required. For an NSE-only first validation, provide the two NSE files and omit the BSE options. The resulting output will show current NSE coverage while BSE remains unpopulated until its verified files are supplied.


## NSE source validation — 2026-12-09

The first NSE-only snapshot was built from the two official NSE CSV exports uploaded on 2026-12-09:

| Source file | Segment | Source rows |
|---|---|---:|
| `EQUITY_L.csv` | MAIN_BOARD | 2,644 |
| `SME_EQUITY_L.csv` | SME | 584 |
| **Total** | | **3,228** |

Validation results: 3,228 unique ISINs; zero duplicate ISINs across the two source files; zero duplicate NSE symbols; zero blank ISINs, symbols or company names; all listing dates parsed successfully. Main Board series were retained as EQ (2,436), BE (175) and BZ (33). SME series were retained as SM (475), ST (108) and SZ (1). Segment assignment comes from the separate official NSE source file, not from the series code.

The generated NSE-only CSV is a validation snapshot, not yet wired into the production pipeline. BSE fields and verified sector/industry classifications remain pending. The source listing-date ranges are 1995-02-08 to 2026-12-09 for the NSE Equity file and 2015-08-13 to 2026-12-08 for the NSE SME file.

## Identity and duplicate rules

1. Merge NSE and BSE listings only when the ISIN matches.
2. Never merge records without ISIN by company name or ticker. Keep exchange-specific IDs and flag coverage limitations.
3. A single ISIN listed on both exchanges becomes one row with both exchange identifiers.
4. If the same ISIN appears in conflicting segments (for example, stale SME and current Main Board registers), mark the record `REVIEW`; do not silently choose a segment.
5. Preserve NSE symbol/series and BSE scrip code/security ID as separate fields.
6. This is a security-level master. Multiple share classes with different ISINs remain separate records, even if issued by the same company.

## Sector, industry and theme fields

The builder joins the existing `security_industry_mapping.csv` by ISIN. It does not infer sector, industry or theme from a company name, ticker or exchange group. Empty classification fields remain empty until verified using the evidence hierarchy in `docs/INDUSTRY_MAPPING_RULES.md`.

## Data governance and limitations

- Exchange registers represent a point-in-time snapshot, not historical listing membership.
- Store the source snapshot date and retrieval timestamp.
- Verify whether each input is a current active-trading list before use.
- Do not treat BSE group letters as an SME/Main Board classification unless the source documentation explicitly defines that meaning.
- Do not automatically scrape exchange pages until access terms and source reliability have been reviewed.
- The first build is a standalone ingestion utility. It does not alter the scheduled NSE Bhavcopy workflow, sector rotation calculations, Google Sheets sync or dashboard.
- Next tasks: validate BSE source files; add automated validation and coverage reports; then integrate the validated NSE/BSE master into stock price history and RS calculations.


## NSE stock relative strength — next build step

The NSE-only stock master is the universe input for `scripts/stock_rs_nifty500.py`. This calculator produces 5D, 30D, 60D and 123D stock relative strength against the Nifty 500 benchmark:

`RS (percentage points) = stock return (%) - Nifty 500 return (%)`

Each stock and the benchmark are joined on identical observed trading dates before the return window is measured. A window is available only when there are at least window + 1 aligned closes. Missing or insufficient history remains blank; it is never filled with zero. The output includes each stock's return, benchmark return, RS, ISIN, NSE symbol, series, segment and aligned-session count.

The existing `data/index_master.csv` stores the Nifty 500 index observations from the NSE PR daily pack. The current repository snapshot has only a short recent history (the backfill log begins 2026-11-02), which is not sufficient for 123D RS. Historical EOD backfill must therefore be completed before production RS values can be published. The existing backfill utility downloads NSE equity bhavcopy and index PR archives, but it also refreshes other analysis outputs; it must be run only in an isolated Phase 1 branch/workflow until validated, not as an unreviewed change to the production pipeline.

The daily equity master must retain all relevant NSE series: EQ, BE, BZ, SM, ST and SZ. The Phase 1 branch adds SZ to the retained series set. The stock RS calculator joins the security master by NSE symbol + series and keeps Main Board and SME as separate segment labels. The current historical source pipeline still needs a real-data coverage check for every SME series before claiming complete history for all SME securities.

The new calculator is tested with synthetic aligned price histories. It is not yet connected to the production workflow or dashboard. Next: backfill enough historical sessions, validate price coverage by segment/series, run the calculator against the NSE master, and only then add dashboard sorting and period selection.
