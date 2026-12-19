# Spec Delta — fixed-income-pipeline

## MODIFIED Requirements

### Requirement: Idempotent Curated Catalog Seeding
The system SHALL maintain a version-controlled curated catalog of liquid Argentine USD corporate bonds (~80–85 instruments covering the top 80 USD species by volume on Data912 plus existing active positions) and synchronize it idempotently into `public.on_catalog` via upsert on `ticker_d`.

#### Scenario: Re-running catalog seed synchronization
- **WHEN** the catalog sync executes multiple times with the same or updated seed file
- **THEN** existing records matching `ticker_d` are updated in place without creating duplicates, and new instruments are inserted

#### Scenario: Preserving existing catalog instruments during expansion
- **WHEN** the curated catalog is expanded from 20 to ~84 instruments
- **THEN** all previously seeded active instruments remain present in `public.on_catalog` so existing foreign-key references in `public.on_positions` and `public.on_snapshots` remain intact

## ADDED Requirements

### Requirement: Pre-Seed Catalog Validation and Market Audit
The system SHALL provide a validation and audit mode that verifies static schedule integrity and dynamic market sanity of all catalog entries against live Data912 quotes before seeding to Supabase.

#### Scenario: Static schedule validation catches malformed entries
- **WHEN** the catalog validator inspects `catalog_seed.json`
- **THEN** it flags duplicate `ticker_d` or `ticker_o` entries, invalid law values outside `('NY', 'ARG')`, non-increasing cashflow dates, mismatches between the final cashflow date and `maturity_date`, zero or negative residual value (`VR <= 0`), and regular coupon amounts inconsistent with `coupon_rate` and remaining principal

#### Scenario: Dynamic market sanity check flags valuation outliers
- **WHEN** the audit runs against live `arg_corp` quotes using the bond math engine
- **THEN** it prints a per-bond audit table and explicitly flags instruments whose computed `parity` falls outside `70%–125%`, whose `tir` falls outside `1%–20%`, whose `residual_value <= 0`, or that lack a valid USD closing price

#### Scenario: Strict audit mode exits non-zero on structural errors
- **WHEN** the catalog audit is invoked in strict mode and one or more entries fail static structural checks
- **THEN** the command exits with a non-zero status code and reports the count of passed and flagged instruments

### Requirement: Passive Out-of-Catalog Liquidity Detection
During each daily market ingestion run, the pipeline SHALL inspect the already-fetched Data912 `arg_corp` quotes and log a summary of liquid USD (`D`) instruments not present in `public.on_catalog` without issuing additional network requests.

#### Scenario: High-volume USD species missing from catalog
- **WHEN** the daily pipeline finishes fetching `arg_corp` quotes and detects active `D` tickers absent from `on_catalog` that exceed the configured liquidity threshold (`v >= 100000` or `q_op >= 50` with `c > 0`)
- **THEN** it logs a warning listing up to the top 10 missing tickers sorted by volume descending, including price, volume, and trade count, without failing or aborting the snapshot upsert

#### Scenario: All liquid USD species are already cataloged
- **WHEN** no out-of-catalog `D` ticker exceeds the configured liquidity threshold
- **THEN** the pipeline completes normally without emitting an out-of-catalog warning
