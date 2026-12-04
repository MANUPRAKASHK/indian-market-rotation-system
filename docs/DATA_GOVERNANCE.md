# Data Governance and Source Controls

## 1. Source hierarchy

For V1, prioritise freely accessible official sources, subject to applicable terms and permissions:
- NSE/BSE daily EOD reports, index values and security masters.
- Official index factsheets, methodology, launch/base dates and constituents.
- Company filings, corporate actions and quarterly results.
- SEBI, NSE and BSE circulars and surveillance notices.

Use other free sources only as labelled supplementary sources after validation. A licensed market-data provider may be considered later if a documented gap justifies the cost. Record provider, licence/terms, endpoint or file type, retrieval timestamp and permitted use.

See [V1 Data Source Strategy](DATA_SOURCE_STRATEGY.md) for the free-data-first policy and paid-data upgrade gate.

## 2. Access and compliance gate

Do not deploy unattended scraping against NSE/BSE pages or endpoints until the applicable terms, permissions and data-reuse rights are confirmed. Public visibility does not automatically grant permission for automated extraction, redistribution or persistent storage.

Before ingestion, document:
- Approved access method and terms.
- Whether automated retrieval is allowed.
- Storage and retention restrictions.
- Whether derived outputs can be displayed or redistributed.
- Rate limits, attribution and any fees.

## 3. Data-quality checks

- Trading date and timestamp are valid and exchange-local.
- No duplicate instrument/date records.
- OHLC relationships are valid; prices and volumes are non-negative.
- Missing sessions are distinguished from missing data.
- Corporate actions are handled consistently.
- Index series and stock series use consistent adjusted/unadjusted conventions.
- Constituent membership has effective dates.
- Stale, partial or anomalous files are quarantined and reported.
- Re-runs are idempotent and do not duplicate observations.
- Source and field-level provenance are retained.

## 4. Missing-data policy

Use the standard statuses: NOT AVAILABLE, NOT PUBLISHED, PENDING VERIFICATION, NOT APPLICABLE and SOURCE UNAVAILABLE.

Never invent, estimate or silently substitute missing values. Missing values remain null/blank in calculations and are never treated as zero. Do not penalise a security solely because its data is unavailable. Display data coverage and confidence separately from strength scores.

## 5. Historical integrity

Store source observations separately from derived calculations. Never overwrite historical score snapshots. Record calculation version and source-data version. Preserve point-in-time constituents when available; otherwise label survivorship bias. Retain original raw files where permitted.

## 6. Regulatory register

Maintain a dated register containing regulator/exchange, circular or notice number, publication date, effective date, subject, affected instruments, source URL, internal interpretation and review status. Distinguish official rules from internal research filters. This register is for research traceability and is not legal advice.
