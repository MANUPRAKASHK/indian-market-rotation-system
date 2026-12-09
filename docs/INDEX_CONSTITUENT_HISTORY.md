# Index constituent membership and history

## Objective

Maintain many-to-many, time-aware relationships between securities and NSE indices. A security may belong to several sectoral or thematic indices at the same time. ISIN is the identity key; symbol and series are retained as exchange identifiers and validation fields.

## Important date distinctions

- `observed_at`: when this system received or recorded a constituent file.
- `as_of_date`: the date the provider says the constituent list represents.
- `effective_from` / `effective_to`: dates on which membership actually starts and ends.
- `index_formation_date`: when the index itself was launched.

These dates are not interchangeable. An index formation date does not establish that today's constituents were members from launch.

## Current seed data

`data/reference/index_constituent_snapshots.csv` contains two user-supplied lists:
- Nifty Chemicals: 20 securities.
- Nifty India Defence: 22 securities.

The lists were supplied in this conversation on 2026-12-09. Their provider as-of date and original source URL were not supplied. Therefore:
- `observed_at=2026-12-09` records ingestion/observation only.
- `as_of_date`, `effective_from` and `effective_to` are intentionally blank.
- `membership_status=SNAPSHOT_DATE_UNKNOWN` means these rows must not be used to assert historical membership on any earlier date.
- `source_type=user_supplied` and `source_reference=user_provided_chat` preserve provenance without claiming independent official verification.

The Nifty Chemicals and Nifty India Defence lists both contain Solar Industries (ISIN INE343H01029). Both memberships must be retained.

## Historical reconstruction policy

1. Prefer official NSE Indices constituent files and official addition/deletion notices.
2. Store announcement date separately from effective date.
3. Apply a change only from its stated effective date. Do not use announcement date as the membership start/end date.
4. A current snapshot can establish membership only for its stated as-of date. If that date is unknown, it is a snapshot with unknown validity, not a dated historical fact.
5. Reconstruct earlier intervals only by chaining verified snapshots and dated additions/deletions. Do not assume membership from index launch.
6. If the chain has gaps, label the interval unknown. Do not silently carry a constituent backwards or forwards across a gap.
7. Retain every verified index membership. Primary benchmark selection is a separate resolver step and must not delete secondary memberships.

## Proposed membership event schema

The snapshot file uses one row per index/security observation. Historical events should be stored separately with:
`index_name,event_type,symbol,isin,announcement_date,effective_date,source_url,source_document,verification_status`

Allowed event types: `ADD`, `DELETE`, `CORPORATE_ACTION`.
Allowed verification states: `VERIFIED_OFFICIAL`, `PENDING_REVIEW`, `UNVERIFIED`.

A materialized membership interval table can later be generated from verified snapshots and events:
`index_name,isin,valid_from,valid_to,history_status,source_event_ids`.

## Validation requirements before RS integration

- Match membership to `unified_stock_master.csv` by exact ISIN.
- Report unmatched ISINs; never silently drop them.
- Check that a given index/ISIN/date is not duplicated.
- Preserve multiple index memberships for the same ISIN.
- Do not calculate historical stock-vs-secondary-index RS where membership on the calculation date is unknown.
- The index price series itself is the official index's continuous published level; constituent membership is used to select the appropriate benchmark association, not to rebuild index levels from constituent prices.

## Official references

- NSE Indices rebalancing calendar: https://www.niftyindices.com/resources/index-rebalancing-schedule
- NSE Indices methodology documents: https://www.niftyindices.com/Methodology
- NSE Indices maintenance overview: https://www.niftyindices.com/resources/tutorial/maintenance-of-indices
