# NSE + BSE Main Board Data Foundation

## Approved scope

V1 price ingestion is limited to **NSE Main Board** and **BSE Main Board**. NSE SME and BSE SME are excluded for now. The security master retains the segment field so SME can be added later without changing the normalized price schema, but the current importer accepts only rows mapped to `LISTING_SEGMENT=MAIN_BOARD`.

## Exchange identity and price separation

- `SECURITY_ID` represents the underlying security/share class.
- `LISTING_ID` represents one exchange-specific listing.
- A dual-listed company may share one `SECURITY_ID`, but NSE and BSE must have separate `LISTING_ID` values and separate price observations.
- Match on the exchange's security/instrument code, with ISIN as a cross-check when present. ISIN-only matching is allowed only when the exchange code is absent and the match is unique and effective-dated.
- Symbol, company name, series, or BSE settlement group alone never establishes identity.
- Effective dates are half-open intervals: `[EFFECTIVE_FROM, EFFECTIVE_TO)`. Adjacent records may meet on the same boundary date without overlap.
- Only `VERIFIED` security-master rows are eligible for price calculations.

## Source position

### NSE

The NSE All Reports page publishes the CM-UDiFF Common Bhavcopy Final ZIP and the CM-MII Security File for NSE-listed securities. The historical archives page is the starting point for multi-session downloads. The legacy NSE SME bhavcopy is deliberately not part of this phase.

Official pages:
- https://www.nseindia.in/all-reports
- https://www.nseindia.in/static/resources/historical-reports-capital-market-daily-monthly-archives

### BSE

SEBI's Equity Cash Market source directory identifies BSE's security-wise price/volume history page. BSE also describes daily EOD bhavcopy and historical market data as information products. This means we should separately validate what can be retrieved publicly per security and what requires a licensed bulk historical feed; do not assume a free, unrestricted multi-year bulk API.

Candidate current CM UDiFF daily file pattern (must pass the controlled live check before use):
`https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_YYYYMMDD_F_0000.CSV`

The feature-branch workflow `.github/workflows/feature-bse-source-validation.yml` and script `scripts/validate_bse_bhavcopy_source.py` test one date in memory. They check HTTP access, required UDiFF fields, exact report date, code/ISIN/close coverage and duplicates. They do not save or import the report.

BSE also publishes a Scrip Master File named `BSE_EQ_SCRIP_DDMMYYYY.csv`. Its documented fields include scrip code, instrument code, settlement group, scrip name, ISIN, security type and trading status. Crucially, **Group Name is a settlement group, not a Main Board/SME label**. The BSE security master must therefore be joined to an authoritative, effective-dated BSE SME platform list so SME listings can be excluded without guessing. The file's security type flag can also distinguish equity from debt and other instruments.

Official pages and formats:
- https://www.sebi.gov.in/curation/equity_cash_market.html
- https://www.bseindia.com/markets/equity/EQReports/StockPrcHistori.aspx?flag=0
- https://www.bseindia.com/markets/MarketInfo/DownloadAttach.aspx?attachedId=e99e2ca5-95d7-4173-83da-7774412bbb2d&id=20220531-44
- https://www.bseindia.com/downloads1/Information_Products_Pricing_Sheet.pdf

## Import and validation

The shared importer is `scripts/data_foundation.py`:

```bash
python scripts/data_foundation.py --exchange NSE --dry-run --validation-report reports/nse_main_board_preimport.csv path/to/nse-report.zip
python scripts/data_foundation.py --exchange BSE --dry-run --validation-report reports/bse_main_board_preimport.csv path/to/bse-report.csv
```

Run one exchange per invocation. The importer rejects SME rows, requires a unique effective-dated verified listing match, cross-checks ISIN when present, hashes source content, and quarantines rejected or conflicting rows. A dry run does not write to the normalized price store. Only after a real BSE report passes the dry-run review should it be imported.

Normalized output:
- `data/normalized/security_prices.parquet`
- `data/normalized/source_manifest.csv`
- `data/normalized/price_quarantine.csv`
- `data/normalized/data_coverage.csv`

The uniqueness key is `(TRADE_DATE, LISTING_ID)`; no NSE/BSE price blending is permitted. No missing price is filled with zero or a stale close. Adjustment basis and source provenance remain explicit.

## Current limitations / next implementation gates

1. The parser and BSE source validator have synthetic UDiFF tests, but the candidate BSE daily endpoint has not yet passed a real download in GitHub Actions.
2. The security-master template is a schema aid, not a verified populated master. Obtain and validate NSE Main Board and BSE listing reference files before importing historical prices. For BSE, add an authoritative SME-platform exclusion list; never infer Main Board from the settlement group.
3. Run the one-day BSE source-validation workflow on a recent completed session. Confirm the actual BSE report format, code/ISIN fields, accessible date range and duplicate behaviour before historical ingestion.
4. Establish the public-vs-licensed terms and practical coverage of BSE historical data before selecting an automated bulk backfill route.
5. The 200-session NSE legacy backfill workflow is separate from this normalized NSE/BSE importer. It does not create BSE normalized prices and does not make Stage 4 ready.
6. Do not deploy, sync Google Sheets, run a production schedule, or merge to `main` as part of this work.

## Change log

- Main Board only: adopted to keep the first NSE/BSE implementation focused and verifiable.
- SME deferred: no SME data is ingested or scored in this phase.
- Half-open effective dates: corrected interval checks so a listing ending on date D is not considered active on D, and a replacement record may begin on D.


### BSE Scrip Master validation gate

A read-only validator and manual workflow have been added:

- Script: `scripts/validate_bse_scrip_master_source.py`
- Workflow: `.github/workflows/feature-bse-scrip-master-validation.yml`
- Candidate BSE-hosted SCRIP.ZIP URL: `https://www.bseindia.com/downloads/Help/file/scrip.zip`

The validator downloads the archive in memory, identifies one CSV/TXT member with the documented standardized fields, and reports row counts, ISIN/code coverage, duplicate scrip codes, security-type distribution, settlement-group distribution and optional instrument status/type distributions. It writes no downloaded file or reference data.

The official BSE Equity Segment Master Circular points members to the Equity Segment SCRIP.ZIP location in the Members Help Desk. The Standardised Security Master format documents Scrip Code, Instrument Code, Group Name, Scrip Name, ISIN CODE and Security Type Flag. BSE's circular also states SME securities are in M, MT, MS or TS settlement groups. These groups are useful as a conservative review signal but are **not a positive Main Board classifier**: Group Name is a settlement group, and those group labels alone must never mark a security as Main Board.

Main Board classification remains blocked until an authoritative, effective-dated BSE SME platform roster or equivalent exchange evidence is available. The classification design must support SME-to-Main-Board migration with a dated segment transition; it must not retroactively relabel the prior SME listing period. An ISIN match can link the underlying security only after exchange-specific listing identity and effective dates are independently verified.

The validator workflow is a source/schema test only. A successful run does not create a populated BSE security master and does not authorize BSE price ingestion.


#### Live BSE Scrip Master observation (11 Dec 2026)

The first live read-only download from the BSE-hosted SCRIP.ZIP candidate returned HTTP 200. The ZIP contained `SCRIP/BSE_EQ_SCRIP_10122026.csv` and other reference members. The current equity master uses BSE UDiFF column names, including `FinInstrmId`, `TckrSymb`, `FinInstrmNm`, `ISIN`, `SctyTpFlg`, `SctySrs`, `SctyStsNrmlMkt`, `InstrmTp`, `FinInstrmTp`, `ListgDt`, `RmvlDt`, `Xchg` and `Sgmt`. The validator was updated to recognise these fields instead of assuming the older `Group Name`-based layout.

The live run initially exposed this schema mismatch; the validator has since been updated and synthetic tests now cover the current UDiFF field names. The current live source-validation workflow is being re-run against the revised parser. No row count, Main Board classification, or security-master population should be treated as verified until that revised run completes successfully.


#### Conservative SME-series screen

The current UDiFF master exposes `SctySrs` (series). BSE's Equity Segment Master Circular states that all SME-platform securities belong to series/groups M, MT, MS or TS. The validator therefore reports a one-sided screening split for `SctyTpFlg=EQ` rows:

- M / MT / MS / TS: `SME_SERIES_CANDIDATE_EXCLUDED` from the Main Board candidate universe.
- Other nonblank series: `MAIN_BOARD_CANDIDATE`, not yet a verified listing.
- Blank series or missing/invalid ISIN: `UNCLASSIFIED` / quarantine for review.

This is intentionally not a positive identification of every security in the M/MT/MS/TS series as SME, nor does it make a listing VERIFIED. A candidate still needs a unique BSE scrip code, valid ISIN, appropriate equity instrument/security type, trading status, and effective-dated identity evidence. Segment migration must be represented by dated listing-segment intervals. The validator reports counts only; it does not write this classification into the security master.


#### Successful live validation summary (report dated 10 Dec 2026)

The revised validator completed successfully in GitHub Actions on 11 Dec 2026:

- BSE-hosted SCRIP.ZIP: HTTP 200.
- Parsed member: `SCRIP/BSE_EQ_SCRIP_10122026.csv`.
- Total master rows: 21,253 across instrument types.
- `SctyTpFlg=EQ`: 7,152 rows; the other rows were debt, government securities and mutual funds.
- Equity rows with valid 12-character ISIN: 7,096.
- Equity rows in M/MT/MS/TS: 597; these were held out of the Main Board candidate screen.
- Equity rows outside those series: 6,555; 6,499 had valid ISIN and 56 were missing/invalid and must be quarantined.
- Duplicate BSE scrip-code rows: 0.

These are source-validation and screening counts, not a verified Main Board universe. The 6,499 records are **Main Board candidates only**. Before setting `VERIFICATION_STATUS=VERIFIED`, each candidate still needs identity/effective-date checks, trading status review, and cross-exchange ISIN reconciliation. The 56 rows without a valid ISIN cannot be linked to `SECURITY_ID` and must not be imported. The 597 M/MT/MS/TS rows remain excluded pending authoritative segment confirmation; the series rule is a one-sided SME exclusion screen, not proof that every such row is an SME listing.

Validation run: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48728293676
Python tests: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48728293851 (79 passed)
Synthetic cross-stage validation: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48728293614 (passed)


#### Segment migration handling

The security-master validator now permits a single exchange-specific `LISTING_ID` to move from SME to Main Board (or vice versa) only through adjacent, non-overlapping effective-date intervals. The underlying `SECURITY_ID` and `EXCHANGE` remain immutable for that `LISTING_ID`. This preserves the migration date without retroactively changing the earlier segment history. A dedicated test covers the SME-to-Main-Board transition.


## BSE candidate extraction and NSE ISIN reconciliation (next gate)

A read-only reconciliation script and workflow are now present:

- Script: `scripts/reconcile_bse_nse_security_masters.py`
- Workflow: `.github/workflows/feature-bse-nse-security-reconciliation.yml`
- BSE source: BSE-hosted SCRIP.ZIP; select exactly one `BSE_EQ_SCRIP_*.csv` UDiFF equity master.
- NSE source: `https://nsearchives.nseindia.com/content/cm/NSE_CM_security_DDMMYYYY.csv.gz`, the archive path for the daily CM-MII Security File published under NSE All Reports. The initial workflow default is 04-Dec-2026 (`04122026`), the latest NSE MII file date exposed by the source page at implementation time.

The script normalizes the BSE and NSE reference fields and creates two short-lived review outputs: (1) BSE Main Board candidate rows with NSE ISIN reconciliation and (2) a BSE reference quarantine. BSE records are candidate rows only when security type is EQ, BSE scrip code and ISIN are valid, series is nonblank, and series is not M/MT/MS/TS. All other records are retained in the quarantine output with a reason. No name/symbol matching is used to link securities.

Reconciliation statuses:
- `ISIN_MATCHED_TO_NSE_REFERENCE`: exactly one NSE reference row has the ISIN.
- `BSE_CANDIDATE_NOT_FOUND_IN_NSE_REFERENCE`: no NSE row has the ISIN.
- `AMBIGUOUS_DUPLICATE_NSE_ISIN`: multiple NSE reference rows have the ISIN.
- `AMBIGUOUS_DUPLICATE_BSE_ISIN`: multiple BSE candidate rows have the ISIN.

A matched ISIN is a cross-reference candidate, not proof of identical underlying security/share class by itself. All output rows remain `PENDING_VERIFICATION`; SECURITY_ID, BSE_LISTING_ID and NSE_LISTING_ID are deliberately blank. The output also carries source dates and BSE listing/removal/status fields when supplied, so later effective-date checks can be performed. No generated reference data is committed to the repository; workflow artifacts expire after 14 days.

The workflow uses NSE MII Security File date 04-Dec-2026 by default, while the BSE SCRIP.ZIP snapshot observed in the previous validation was dated 10-Dec-2026. This date difference is explicit in the output and must be considered during reconciliation; it is not a same-day snapshot. Do not infer a listing event or segment migration from a cross-date mismatch.

This stage does not create the verified security master, does not import prices, and does not merge to main. It must pass the live NSE download/schema test and its generated reports must be reviewed before any IDs are assigned.


### NSE reference equity filter

The NSE CM-MII security file contains multiple instrument types, not just equity shares. The UDiFF security master exposes `SctyTp` (security type); the exchange file-format definition identifies value `0` as equities, `1` as preference shares, `2` as debentures, `3` as warrants and `4` as miscellaneous. The reconciliation now requires `SctyTp=0` before an NSE record can be considered for ISIN matching.

NSE's official Legend of Series identifies `SM` as fully paid SME rolling settlement and `ST/SZ` as SME trade-for-trade series. NSE's SME segment description confirms SM and ST as the rolling and trade-for-trade SME series. The reconciliation therefore excludes NSE `SM/ST/SZ/SO` from the Main Board comparison. This avoids allowing SME or non-equity duplicate ISIN records to create false ambiguity in the NSE cross-reference.

Sources:
- NSE Legend of Series: https://betanseapi.nseindia.com/static/market-data/legend-of-series
- NSE SME Market Sub-Segments: https://betanseapi.nseindia.com/static/products-services/emerge-sme-market-segment
- Security type field definition (MII standard field description): `SctyTpFlg` values 0–4 distinguish equities, preference shares, debentures, warrants and miscellaneous instruments.

This remains a current-snapshot candidate screen. It does not establish the full historical period during which a listing belonged to SME or Main Board; listing migrations require effective-dated evidence.


### Live BSE–NSE reconciliation result (run 11 Dec 2026)

The revised workflow successfully downloaded and parsed both exchange reference files and generated review-only artifacts:

- BSE SCRIP.ZIP member: `SCRIP/BSE_EQ_SCRIP_10122026.csv` (10-Dec-2026 snapshot).
- NSE CM-MII Security File: `NSE_CM_security_04122026.csv.gz` (04-Dec-2026 snapshot).
- BSE master: 21,253 rows; 7,152 EQ records; 6,499 current Main Board candidates after the conservative BSE SME-series screen; 597 SME-series candidates held out; 56 equity rows with missing/invalid ISIN quarantined.
- BSE candidate ISIN duplicate groups: 520. The corresponding 1,192 rows remain ambiguous and are not linked to an underlying SECURITY_ID. Sample duplicate groups show pairs of distinct BSE scrip codes for the same ISIN (for example, symbols with and without a trailing #); the current source does not provide enough verified effective-date evidence to choose one. Both rows remain in the candidate report with `AMBIGUOUS_DUPLICATE_BSE_ISIN`.
- NSE master: 38,671 total records; 23,018 `SctyTp=0` equity records; 1,858 NSE SME-series rows held out; 7,583 records in the Main Board primary-series screen (EQ/BE/BZ and partly-paid E@/X@ patterns); 7,378 with valid ISIN; 3,755 unique ISINs.
- NSE multiple series rows for the same symbol/name/ISIN are collapsed to one ISIN identity for reconciliation. If one ISIN maps to multiple distinct NSE symbol/name identities, it remains ambiguous.
- BSE candidate outcomes: 2,312 unique ISIN matches to the NSE Main Board reference, 2,995 BSE candidates not found in the NSE reference snapshot, and 1,192 ambiguous BSE duplicate-ISIN rows. These three groups total 6,499.

**Interpretation:** 2,312 is a cross-reference candidate count, not a verified dual-listed-security count. The 2,995 not-found records may include BSE-exclusive listings, stale/delisted records, or timing differences between the 04-Dec NSE and 10-Dec BSE snapshots; they are not automatically confirmed BSE-exclusive listings. The 1,192 ambiguous rows must remain unresolved until authoritative BSE listing evidence distinguishes the duplicate scrip codes. BSE listing/removal date and normal-market status fields were blank in the observed BSE master for the reviewed examples; the separate BSE master status field is retained as raw evidence, not treated as sufficient proof of active listing.

All reconciliation rows remain `PENDING_VERIFICATION`; all `SECURITY_ID`, `BSE_LISTING_ID` and `NSE_LISTING_ID` fields remain blank. No security master was populated, no prices were imported, and no source files were committed. The workflow artifact contains:
- `bse_main_board_candidates_nse_isin_reconciliation.csv`
- `bse_security_master_quarantine.csv`
- `reconciliation_summary.json`

Successful workflow: https://github.com/MANUPRAKASHK/indian-market-rotation-system/actions/runs/48731088704
Artifact expires after 14 days: 25-Dec-2026.


### Focused BSE duplicate-code validation (11 Dec 2026)

The duplicate BSE ISIN issue is now handled by a separate, narrow validation step rather than by changing the full data foundation:

- Script: `scripts/validate_bse_candidate_codes.py`
- Workflow: `.github/workflows/feature-bse-code-validation.yml`
- Input: the existing BSE candidate reconciliation CSV plus one official BSE daily CM UDiFF Bhavcopy.
- Output: `bse_candidate_bhavcopy_code_validation.csv` and `bhavcopy_code_validation_summary.json`.

The validator joins each candidate on **both exact BSE exchange code and ISIN** to the daily Bhavcopy. Duplicate-ISIN groups receive one of these outcomes:

- `ONE_CANDIDATE_CODE_CONFIRMED_IN_CURRENT_BHAVCOPY`
- `MULTIPLE_CANDIDATE_CODES_PRESENT_IN_CURRENT_BHAVCOPY`
- `BHAVCOPY_HAS_ISIN_BUT_NOT_CANDIDATE_CODE`
- `NO_CANDIDATE_CODE_FOR_ISIN_IN_CURRENT_BHAVCOPY`

This is evidence about the selected trading date only. A single code appearing in the Bhavcopy is a current-code candidate, **not proof of the full historical effective period** and not automatic permission to assign a LISTING_ID or mark a listing VERIFIED. Both codes remain visible in the output; no blanket 400,000 offset rule is used. If both or neither candidate codes appear, the group remains unresolved.

BSE's published security-master format explicitly defines Scrip Code as the numeric security identifier and Instrument Code as the symbol; the settlement Group Name is a separate field. The official BSE trade-file format also says the Scrip Code is the identifier from the security master. Therefore parser logic must not infer a code from the symbol or settlement group, and must validate the code/ISIN pair against the daily exchange file. Official format references:
- https://www.bseindia.com/markets/MarketInfo/DownloadAttach.aspx?attachedId=e99e2ca5-95d7-4173-83da-7774412bbb2d&id=20220531-44
- https://www.bseindia.com/downloads1/Online_Trade_file_Equity.pdf

The original full reconciliation workflow is now manual-dispatch only. The new focused workflow runs only the dedicated tests and the two reference-file steps needed to produce the BSE current-session check. It does not run the full five-stage pipeline or the full project test suite.
