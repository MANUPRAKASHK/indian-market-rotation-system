# V1 reconciliation and operational readiness

## Reconciliation

The latest `main` commit at inspection was `00aceeff` (`Update market data and sector rotation 2026-12-10`), parent `e14e98d`, the common ancestor of the V1 branch. It updates the legacy daily data outputs and adds the 2026-12-10 daily gzip plus two raw ZIPs. It did not change V1 modules or dashboards. The merge into `codex/five-stage-v1` completed with Git's `ort` strategy and no conflicts; both the main data update and V1 changes are retained.

The raw ZIPs were already committed by the main-branch bot. They have not been removed or rewritten. The repository `.gitignore` ignores `data/`, CSVs, XLSX files and Parquet by default. The V1 production workflow now stages an explicit allowlist; it does not stage `data/raw/**` or `security_prices.parquet`. The current main-branch workflow before this V1 change used `git add -f data`, which stages every file under `data/` and is the reason raw archives entered ordinary commits. Keep the explicit allowlist when reviewing this branch.

## Workflow dependency order and side effects

`.github/workflows/main.yml` order is:

1. Install Python 3.12 dependencies and run pytest.
2. Run either the requested historical backfill, or fetch one NSE session and update index history.
3. In daily mode, refresh existing legacy sector rotation, indicators and constituent RS.
4. Calculate Stage 3 historical index rotation, participation, market environment and V2 scorecard.
5. Calculate Stage 4 daily stock RS, completed weekly/monthly RS and technical discovery.
6. Calculate Stage 5 point-in-time fundamentals and the alert-ready CSV.
7. Stage only the named outputs/reference files, commit to the workflow's current ref, and rebase on `main`.
8. For non-backfill runs on `main`, deploy Pages and invoke the existing Apps Script sync.

`data_foundation.py` and `import_index_files.py` are import tools, not automatic downloads. The workflow does not fabricate or download verified security masters, BSE prices, constituent membership, corporate actions or fundamentals. Daily NSE price refresh still updates the legacy `bhav_master.csv`; it does not by itself create or persist the normalized Parquet store. A complete backfill of the normalized store is therefore blocked on verified inputs and an approved persistence/bootstrap route.

The `update` job and its Pages/Sheets dependents now require `github.ref == refs/heads/main`. A manual dispatch of `main.yml` from a feature branch therefore skips all production data, commit, deployment and Google Sheets jobs. Pushes to a feature branch run the read-only `tests.yml` and `sample-validation.yml` jobs only. Neither test workflow invokes the data pipeline or exchange downloads.

## Import formats and commands

The NSE raw archive in the merged main update contains the current CM UDiFF fields `TradDt`, `FinInstrmId`, `ISIN`, `TckrSymb`, `SctySrs`, `OpnPric`, `HghPric`, `LwPric`, `ClsPric`, and `TtlTradgVol`. `scripts/data_foundation.py` normalizes these, the older NSE `DATE/SYMBOL/SERIES/ISIN/OPEN/HIGH/LOW/CLOSE/TOTTRDQTY` layout, and common legacy BSE fields including `DATE`/`DATE1`, `SC_CODE`/`SCRIP_CODE`, `ISIN_CODE`, OHLC, and `NO_OF_SHRS`/`NO_OF_SHARES`. `TRADING_DATE` is accepted as a BSE trade-date alias in the Main Board importer. BSE CM UDiFF names overlap the fields checked in the NSE archive, but no real BSE price report is present here to verify the full BSE row format. BSE codes, ISINs and NSE instrument identifiers are only keys into the verified effective-dated security master; symbol or series alone is rejected. Do not map BSE settlement group to Main Board/SME.

No BSE price report is present in this checkout. BSE UDiFF uses the standardized field names above; the legacy BSE aliases are covered by synthetic parser tests, but must be validated against the actual BSE report supplied before a historical import. The main commit's `PR101226.zip` contains a corporate-action CSV, not BSE equity prices.

Example read-only pre-import check for a multi-file exchange batch:

```powershell
python scripts/data_foundation.py --exchange NSE --dry-run --validation-report reports\nse_preimport.csv path\to\nse-day-1.zip path\to\nse-day-2.csv
python scripts/data_foundation.py --exchange BSE --dry-run --validation-report reports\bse_preimport.csv path\to\bse-history.zip path\to\bse-day.csv
```

The dry run validates listing matches, reports source hashes, accepted/rejected rows and proposed row count, and does not alter the Parquet store, manifest, quarantine or coverage files. If an optional report path is supplied, only that report file is written. Review any `PARTIAL` or `REVIEW REQUIRED` source before importing.

After review, rerun without `--dry-run` using the same input files. The importer appends to `data/normalized/security_prices.parquet`, de-duplicates identical date/listing observations, preserves a previously accepted price when a new file conflicts, and records the new conflicting rows in `data/normalized/price_quarantine.csv`. It also records hashes and counts in `source_manifest.csv`; when a verified calendar exists it refreshes `data_coverage.csv` by exchange and segment.

To reprocess a corrected full source file, name it exactly as it was imported and explicitly identify that source. For a ZIP member, use the manifest's `archive.zip:member.csv` source name:

```powershell
python scripts/data_foundation.py --exchange NSE --replace-source "nse_cm_20261210.zip:BhavCopy_NSE_CM_0_0_0_20261210_F_0000.csv" path\to\corrected-nse_cm_20261210.zip
```

Replacement is refused if that corrected source has rejected rows. Pass the complete corrected report; absent rows in a replacement are removed because the replacement is treated as a full report. Index reports accept multiple CSV/ZIP inputs with `scripts/import_index_files.py`. Their legacy `index_master.csv` columns are unchanged. For a validated correction, `--replace-observations` replaces only DATE/INDEX keys present in the batch and aborts if any row is rejected or conflicting.

The price importer accepts multiple CSV/ZIP price inputs for one exchange per invocation; run it separately for NSE and BSE. The index importer accepts multiple CSV/ZIP index inputs. Neither is a general importer for reference updates. Security master, listing history, calendar, verified membership, classification, group benchmark mapping, corporate actions, and fundamental observations must be supplied in the documented canonical CSV schemas. `data_foundation.py` exposes validators for security master, listing history, calendar, and corporate actions, but does not provide a CLI to validate/import all of those files as one batch. `fundamentals.py`, `sector_participation.py`, and `stock_discovery.py` validate relevant input fields when calculating. There is no dedicated fundamental-source parser or unified pre-import report for every reference type yet. Keep one source report per file and preserve original files; do not mix raw-source columns with normalized reference schemas.

## Output and consumer map

| Generated file | Producer | Consumer |
|---|---|---|
| `sector_rotation.csv` | `sector_rotation.py` | Existing `dashboard/index.html`, `google_sheets/Code.gs` |
| `stock_indicators.csv` | `stock_indicators.py` | Existing dashboard/Google Sheets contract |
| `stock_relative_strength.csv` | `stock_relative_strength.py` | Existing dashboard/Google Sheets contract |
| `sector_index_rotation_history.csv` | `sector_rotation_history.py` | `dashboard/market-overview.html`, `dashboard/sector-rotation-stage3.html` |
| `sector_participation_history.csv` | `sector_participation.py` | Stage 3 dashboard |
| `sector_rotation_scorecard_v2.csv` | `sector_rotation_v2.py` | Stage 3 dashboard |
| `market_environment_history.csv` | `market_environment.py` | Market overview and stock technical scoring |
| `stock_rs_daily_history.csv` | `stock_rs_daily.py` / `stock_discovery.py` | `dashboard/stock-discovery.html` |
| `stock_rs_weekly_history.csv`, `stock_rs_monthly_history.csv` | `stock_rs_period_scans.py` / `stock_discovery.py` | Stock discovery frequency tabs |
| `stock_discovery_history.csv`, `stock_discovery_weekly.csv`, `stock_discovery_monthly.csv` | `stock_technical.py` / `stock_discovery.py` | Stock discovery setup tabs |
| `fundamental_quality_history.csv` | `fundamentals.py` | `dashboard/fundamentals.html` |
| `research_alerts_history.csv` | `research_alerts.py` | Alert-ready CSV; no delivery service |

Every generated CSV above is on the V1 workflow's explicit commit allowlist. The legacy `sector_rotation.csv` and `stock_relative_strength.csv` producers, schemas, dashboard consumer and `google_sheets/Code.gs` were not changed. New dashboards read the corresponding new CSV names from the public repository's `main/data/` URL, so a feature-branch dashboard deployment would have shown main-branch data; the new branch guard prevents that deployment path.

Status labels are explicit but not yet a single cross-module enum. Current calculations use values such as `NOT AVAILABLE`, `INSUFFICIENT HISTORY`, `MISSING EXACT-DATE PRICE`, `PENDING CALENDAR VERIFICATION`, `PENDING VERIFICATION`, `MIXED ADJUSTMENT BASIS`, `PARTIAL`, and `DATA QUALITY ERROR`. Missing price, mapping and financial inputs are not converted to zero. Several command-line entry points still emit header-only output when required normalized data is absent and exit successfully; they print an unavailable message, but a centralized machine-readable run-readiness report and fail-closed production gate have not been added. Therefore the dependency audit finds a remaining operational gap: absent normalized prices can create empty daily/period stock-RS outputs that a successful workflow could commit. Do not run production until a readiness gate is implemented and the normalized store is seeded.

## Historical price persistence decision

No safe, approved durable store is configured. The GitHub repository is public, so GitHub Actions artifacts are readable by repository readers. GitHub currently limits public-repository artifacts to a maximum 90-day retention. A rolling full-store artifact could bridge consecutive successful scheduled runs, but it would expose all normalized history to the public and would not be durable after a long outage. It is not enabled here.

Available choices and exact setup requirements:

1. **GitHub Actions artifact (no new service/secret):** authorize storing and exposing only data that is legally redistributable in this public repository; set/retain artifact policy up to 90 days; add `actions: read` token permission for restore and upload the versioned normalized store after a successful import. Re-import from source archives is required after an outage beyond retention. Not suitable for restricted/paid exchange data.
2. **Private object storage (durable/private):** select a provider and region; create a private bucket/container; define retention, encryption, versioning and backup; approve costs; grant the workflow least-privilege access using OIDC or a user-configured secret; implement restore/publish and integrity checks. No provider or credentials are selected in this branch.
3. **GitHub data branch or release assets:** public to repository readers, history/size and retention need management, and it risks storing large Parquet files in Git or public releases. Not recommended as the default.

Because the only already-approved persistence resource is publicly readable and expires, historical normalized prices cannot yet be guaranteed to survive an arbitrary gap or remain private. The source importer is append-safe and correction-capable, but persistence is not operationally complete until the storage policy is chosen and a seed store can be restored on a fresh Actions runner.

## Synthetic sample validation

`.github/workflows/sample-validation.yml` runs only `tests/test_v1_integration_fixture.py` on push, pull request and manual dispatch with Python 3.12. It generates synthetic in-memory prices and references, writes round-trip CSVs only under pytest's temporary directory, and checks NSE/BSE, Main Board/SME, a synthetic dual listing with independent listing dates, Nifty 500 RS, completed period scans, Stage 3 rotation/breadth/scorecard, fundamentals and dashboard filenames. The fixture is explicitly synthetic and is never written into `data/`. There are no authoritative dual-listing sample records in the checkout.

## Controlled backfill readiness

**Not ready for a controlled full real-data backfill yet.** The following must be supplied and validated first: effective-dated NSE/BSE security master; exact BSE price sample plus full date-wise price reports; completed NSE/BSE calendars; Nifty 500 index history and any sector index reports needed for the requested period; point-in-time index constituents/weights; verified classification and benchmark mappings; corporate actions/adjustment factors or an explicit unadjusted basis; point-in-time fundamental observations and company events if Stage 5 should be populated. A durable store/bootstrap route also needs approval. Start with a small dry-run batch and coverage review after those are available; do not invoke the production workflow against an unseeded normalized store.


## Central operational readiness gate (V1)

The reusable gate is implemented in `scripts/operational_readiness.py` and is run by the production workflow after the exchange/index update steps and before Stage 3–5 calculations.

### Status meanings

- **READY** — index history, normalized verified prices, effective-dated verified security master, verified NSE and BSE open-session calendars, and sourced verified fundamental observations are available.
- **READY_WITH_LIMITATIONS** — the index-only Stage 3 path can run, while one or more stock/fundamental stages are unavailable. Unavailable stages are skipped; their existing outputs are preserved.
- **BLOCKED** — the required Nifty 500 index history is missing, invalid, or has no valid observations. Stage 3 and downstream calculations do not run.

The gate distinguishes a valid calculation that returns zero qualifying signals from an unavailable calculation: readiness checks the inputs and does not require any stock signal to exist.

### Mandatory and optional dependencies

| Stage | Mandatory inputs | Optional inputs / limitations |
|---|---|---|
| Stage 3 index rotation and market environment | Valid `data/index_master.csv` with positive Nifty 500 observations | Fewer than 253 benchmark sessions warns that longer windows are not yet available |
| Stage 3 participation | Index history; the participation producer emits explicit unavailable breadth rows when verified membership inputs are absent | Normalized prices, verified membership and calendar enable actual breadth |
| Stage 4 stock RS and technical discovery | Non-empty normalized Parquet prices; all rows verified and keyed to verified listing IDs; effective-dated security master; verified NSE and BSE open-session calendar; Nifty 500 history | Classification and index membership are optional and must remain explicitly unavailable when absent |
| Stage 5 fundamentals | Sourced, verified point-in-time fundamental observations | Verified classifications and complete comparative periods improve sector ranking and Piotroski coverage |
| Research alerts | Stage 4 is allowed to run | Alerts are skipped when Stage 4 is unavailable so an empty alert file cannot replace a prior result |

The price gate rejects empty stores, missing required fields, invalid dates/closes, unknown exchange/segment values, non-verified rows, unverified listing IDs, duplicate date/listing observations, and unknown/mixed adjustment bases. It reports NSE/BSE Main Board/SME verified listing counts separately.

### Running the check

```bash
python scripts/operational_readiness.py
python scripts/operational_readiness.py --report reports/operational_readiness.json
```

For GitHub Actions, pass `--github-output "$GITHUB_OUTPUT"`; the script exports stage permission flags for conditional execution. The JSON report includes the UTC generation time, commit SHA, overall status, stage permissions, benchmark and price coverage, verified listing counts, individual checks and limitations.

### Interpretation and backfill boundary

Warnings do not convert missing data into zero and do not silently relax a mandatory stage dependency. A missing normalized store or reference file skips Stage 4; missing verified fundamental observations skips Stage 5. A blocked index foundation stops the workflow before Stage 3–5 outputs can be committed. The report is committed with the normal allowlist for auditability.

This gate does not create a durable store, download exchange data, verify an exchange source, or authorize a backfill. Real NSE/BSE backfill remains blocked until verified reference files, source samples, index history, corporate-action/adjustment policy and an approved durable persistence/bootstrap route are supplied and validated.
