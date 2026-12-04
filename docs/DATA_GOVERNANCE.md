# Data Governance and Source Controls

## 1. Source hierarchy

Prefer official sources for:
- Index factsheets, methodology, launch/base dates and constituents.
- Exchange security masters, corporate actions and official EOD records.
- Company filings and quarterly results.
- SEBI, NSE and BSE circulars and surveillance notices.

A licensed market-data provider may be used where official public access is unsuitable for automated collection. Record provider, licence/terms, endpoint or file type, retrieval timestamp and permitted use.

## 2. Access and compliance gate

Do not deploy unattended scraping against NSE/BSE pages or endpoints until the applicable terms, permissions and data-reuse rights are confirmed. Public visibility does not automatically grant permission for automated extraction, redistribution or persistent storage.

Before production ingestion, document:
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

## 4. Historical integrity

Store source observations separately from derived calculations. Never overwrite historical score snapshots. Record calculation version and source-data version. Preserve point-in-time constituents when available; otherwise label survivorship bias.

## 5. Regulatory register

Maintain a dated register containing regulator/exchange, circular or notice number, publication date, effective date, subject, affected instruments, source URL, internal interpretation and review status. Distinguish official rules from internal research filters. This register is for research traceability and is not legal advice.
