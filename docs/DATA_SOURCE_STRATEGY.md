# V1 Data Source Strategy — Free Data First

## 1. Policy

V1 will begin with freely accessible data sources, prioritising official exchange publications. The project will not purchase NSE, BSE or third-party market-data subscriptions at the outset.

The purpose of this phase is to understand the market behaviour, test the rotation methodology, measure data completeness and reliability, and identify the limitations of free sources. A paid data subscription may be considered only after this evaluation demonstrates a specific need.

Free access does not automatically mean unrestricted automated collection, storage or redistribution. Before automation, confirm the applicable website terms, permitted access method, retention and reuse rights. Use only permitted public downloads or approved access methods.

## 2. Preferred V1 source order

1. NSE freely accessible daily reports for NSE-listed securities and indices, where available and permitted.
2. BSE freely accessible daily reports for BSE-listed securities and indices, where available and permitted.
3. Official company filings and exchange announcements for corporate actions, financial results and material disclosures.
4. Other free sources only as clearly labelled supplementary sources, after field-level comparison and validation.

Do not silently replace an official-source value with a third-party value. Store source identity and field-level provenance. If a field cannot be obtained or validated, mark it using the standard data-status vocabulary.

## 3. Free-data validation period

Measure and retain, at minimum:

- Daily file availability and publication delay.
- Successful retrieval rate and missing trading sessions.
- Required-field completeness (OHLC, volume, turnover, identifiers and index values).
- Duplicate, stale, malformed and anomalous records.
- Symbol, series and ISIN mapping stability.
- Corporate-action and adjusted-price treatment.
- Historical depth and point-in-time constituent availability.
- Index/stock coverage, including SME and BSE-exclusive securities.
- Reconciliation differences between exchange reports and any supplementary source.
- Operational effort, rate limits, format changes and recovery from missed downloads.

Maintain a dated data-quality report. A missing observation must not be interpreted as zero return, zero volume or a market holiday unless independently established.

## 4. Standard data statuses

- NOT AVAILABLE — data could not be obtained.
- NOT PUBLISHED — the source has not published the data.
- PENDING VERIFICATION — data exists but has not been confirmed.
- NOT APPLICABLE — the field does not apply.
- SOURCE UNAVAILABLE — the source could not be accessed.

Missing values remain null/blank in calculations; they are never fabricated or silently converted to zero. Do not penalise a stock or index merely because a data field is unavailable. Display coverage and confidence separately from strength scores.

## 5. Upgrade decision: when to consider paid data

A paid subscription can be evaluated when one or more material limitations are demonstrated, such as:

- Repeated or material gaps in daily EOD coverage.
- Unreliable publication timing that disrupts the intended workflow.
- Insufficient historical depth for backtesting.
- Missing or inconsistent corporate-action-adjusted history.
- Inadequate point-in-time constituent or index history.
- Missing BSE/SME coverage required by the project.
- Format instability or access restrictions that make permitted automation impractical.
- A need for service-level guarantees, support or explicit data-use rights.

Before purchase, compare candidate providers on exact fields, instruments, history, latency, corrections, corporate actions, API/download limits, licence terms, storage/retention, derived-output display rights and total cost. Do not assume a subscription resolves every data-quality issue.

## 6. Upgrade approval gate

Do not switch to paid data merely because it is available. Prepare a documented comparison showing:
1. What the free source fails to provide.
2. How often and how materially it fails.
3. Which system calculations or decisions are affected.
4. Which paid product resolves the gap and what it still does not cover.
5. Cost and permitted usage.
6. A test period and acceptance criteria.

The project owner can then approve or defer the upgrade. Keep the free-source pipeline and historical raw files where permitted, so that results remain auditable and comparable.

## 7. V1 operating principle

**Free data first → measure reliability → validate the rotation system → identify material gaps → consider paid data only when justified.**

This policy is specific to the initial development and testing phase. Source selection and licence status must be reviewed when the system moves toward production or commercial distribution.
