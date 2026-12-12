# Files Needed to Populate the System

The repository contains sample/current NSE equity and NSE index history, but no
verified NSE/BSE security master, exchange-aware normalized stock prices, point-
in-time index membership, trading calendar, or verified fundamentals. The
calculation modules accept user-supplied files and do not infer missing facts.

Send files in date-wise batches or as a single multi-date archive. CSV and ZIP
archives containing CSVs are accepted by `scripts/data_foundation.py`. Include
the source report name/date in each filename. Keep original files unchanged.

## 1. Security master — one effective-dated row per listing version

Required `data/reference/security_master.csv` columns:

`SECURITY_ID,LISTING_ID,ISIN,EXCHANGE,LISTING_SEGMENT,EXCHANGE_SECURITY_CODE,SYMBOL,SERIES,COMPANY_NAME,EFFECTIVE_FROM,EFFECTIVE_TO,LISTING_STATUS,VERIFICATION_STATUS,SOURCE`

`LISTING_SEGMENT` is `MAIN_BOARD` or `SME`; `EXCHANGE` is `NSE` or `BSE`.
Verification is `VERIFIED`, `PENDING_VERIFICATION`, `PROVISIONAL`, or
`REJECTED`. Listing status is `ACTIVE`, `SUSPENDED`, `DELISTED`, or `MIGRATED`.
Use distinct `SECURITY_ID`s for distinct tradable instruments/share classes.
Dual listings may share a `SECURITY_ID` only with authoritative identity
evidence; they always have different `LISTING_ID`s and exchange-specific
effective dates/codes. Provide a new effective-dated row for symbol/code/segment
changes. Do not use company name, ticker, or settlement group as identity proof.

## 2. EOD price files

Provide NSE and BSE separately. Each file/row set must identify the exchange and
report date in its source metadata or filename and include the exchange code or
ISIN plus a trade date. Accepted field aliases include common `DATE`/
`TRADE_DATE`, `SYMBOL`, `SERIES`, `ISIN`, `SC_CODE`/`SCRIP_CODE`/
`EXCHANGE_SECURITY_CODE`, `OPEN`, `HIGH`, `LOW`, `CLOSE`, and `VOLUME` names.
The importer maps a row only to exactly one verified, effective listing record.
Ambiguous/unmatched rows are quarantined. Specify whether prices are adjusted;
otherwise their adjustment status remains `UNKNOWN` and long-horizon results are
flagged for review.

Run, after supplying the verified master:

```powershell
python scripts/data_foundation.py --exchange NSE path\to\nse-file-1.zip path\to\nse-file-2.csv
python scripts/data_foundation.py --exchange BSE path\to\bse-file.zip
```

The importer writes exchange-aware `data/normalized/security_prices.parquet`,
`source_manifest.csv`, and `price_quarantine.csv`. It rejects conflicting
`TRADE_DATE/LISTING_ID` closes. Source SHA-256 hashes are recorded. Do not put
large raw files or normalized Parquet into Git.

Normalized rows use this contract:
`TRADE_DATE,SECURITY_ID,LISTING_ID,ISIN,EXCHANGE,LISTING_SEGMENT,EXCHANGE_SECURITY_CODE,SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,VOLUME,PRICE_ADJUSTMENT_STATUS,PRICE_SOURCE,VERIFICATION_STATUS`.
Do not fill missing values or merge price rows across listings. Use one
consistent adjustment basis within every calculation window.

## 3. Index prices

The existing `data/index_master.csv` uses:
`DATE,INDEX,PREV_CLOSE,OPEN,HIGH,LOW,CLOSE,HI_52_WK,LO_52_WK,CATEGORY`.
Provide completed daily closes for Nifty 500 and any additional official broad,
sectoral, thematic, and market-cap indices. Include provider index name/code,
report date, source, and adjustment/return basis in the source manifest. Do not
substitute a different index for Nifty 500.

For user-supplied index reports, `scripts/import_index_files.py` accepts any
number of CSV files or ZIP archives containing CSV files and merges valid rows
into the existing schema without changing its columns:

```powershell
python scripts/import_index_files.py path\to\index-pack.zip path\to\older-indexes.csv
```

The date/index close key is idempotent; conflicting closes are quarantined.

## 4. Trading calendar

Provide `data/reference/trading_calendar.csv` with:
`EXCHANGE,SESSION_DATE,SESSION_STATUS,SOURCE,VERIFICATION_STATUS`.
Permitted session states are `OPEN`, `SPECIAL_OPEN`, `HOLIDAY`, `CANCELLED`,
and `UNKNOWN`. Include a complete calendar through each period being evaluated;
otherwise weekly/monthly period completion cannot be certified. An absent price
row is not evidence of a holiday.

## 5. Point-in-time index constituents and weights

Provide `data/reference/verified_index_membership.csv` with:
`INDEX,CATEGORY,SECURITY_ID,LISTING_ID,EXCHANGE,LISTING_SEGMENT,EFFECTIVE_FROM,EFFECTIVE_TO,WEIGHT_PCT,SOURCE,VERIFICATION_STATUS`.
Membership dates are inclusive. Weights must be point-in-time and expressed as
percentages for the documented index. Keep Main Board/SME and NSE/BSE listing
records distinct. If an index methodology gives membership only by security,
provide an authoritative listing mapping; the software will not choose one by
symbol.

## 6. Verified security classifications and group benchmarks

Provide `data/reference/verified_security_classification.csv` with:
`SECURITY_ID,SECTOR_ID,INDUSTRY_ID,THEME_IDS,MARKET_CAP_GROUP,EFFECTIVE_FROM,EFFECTIVE_TO,SOURCE,VERIFICATION_STATUS`.
Use verified sources and inclusive effective dates. `THEME_IDS` may contain
multiple documented IDs. Do not assign a classification from a ticker or
company name. A classification can be blank when the source does not establish
it.

Where a sector-to-index relationship is needed, provide
`data/reference/group_benchmark_mapping.csv` with:
`GROUP_TYPE,GROUP_ID,BENCHMARK_INDEX,WEIGHTING_METHOD,EFFECTIVE_FROM,EFFECTIVE_TO,SOURCE,VERIFICATION_STATUS`.
Permitted group types are `SECTOR`, `INDUSTRY`, and `THEME`; use `EQUAL` or
`INDEX_WEIGHTED` only where the method is evidenced and documented. The current
stock opportunity score consumes verified `SECTOR` mappings only. Custom
industry/theme baskets remain unavailable until verified constituent data and
the corresponding calculation method are supplied.

## 7. Corporate actions

Provide dated official split, bonus, rights, merger/demerger, dividend, and
symbol/code change records with `SECURITY_ID` or `LISTING_ID`, action type,
announcement/effective/ex-date, ratio/cash amount, source, and verification
status. Until complete adjustment factors are available, prices are explicitly
unadjusted and long-horizon RS is flagged as potentially distorted. Adjusted
and unadjusted price histories are never silently mixed.

## 8. Listing history / IPO data

Provide one record per exchange listing with `LISTING_ID`, `SECURITY_ID`,
`EXCHANGE`, exchange-specific listing date, listing price, listing-day high,
low, close, exchange code, segment, source, and verification status. Preserve
different NSE and BSE listing dates. Unknown listing-day values remain blank.

## 9. Fundamentals and company events

Provide `data/reference/fundamental_observations.csv` as wide, point-in-time
records with at least:
`SECURITY_ID,PERIOD_END,PERIOD_TYPE,PUBLICATION_DATE,REVENUE,REVENUE_GROWTH_PCT,NET_PROFIT,NET_PROFIT_GROWTH_PCT,OPERATING_PROFIT,OPERATING_MARGIN_PCT,EPS,ROE_PCT,ROCE_PCT,DEBT_TO_EQUITY,CFO,FCF,PROMOTER_HOLDING_PCT,PROMOTER_HOLDING_CHANGE_PP,CAPEX_GROWTH_PCT,ORDER_BOOK_GROWTH_PCT,SOURCE,VERIFICATION_STATUS`.
Provide quarterly, half-yearly, and annual periods where available. Publication
date is mandatory for look-ahead-safe history. Values must include units and
consolidation basis consistently; do not mix standalone and consolidated
statements without labeling. Company-event records should include event type,
announcement/publication date, source, and verification status.

## Coverage limitations

The current pipeline's `bhav_master.csv` remains the legacy NSE price contract.
It does not carry verified `SECURITY_ID`/`LISTING_ID` or a verified Main Board /
SME classification. It cannot safely be treated as the Stage 1 normalized
security-price store. BSE and SME coverage, point-in-time memberships, and
fundamental scores remain unavailable until their reference/source files are
provided and validated.
