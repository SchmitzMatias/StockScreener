# fixed-income-pipeline Specification

## Purpose

Provides relational storage with Row Level Security, idempotent catalog seeding, automated daily Argentine corporate bond ingestion from Data912, and isolated CI/CD execution for the Fixed Income module.

## Requirements

### Requirement: Fixed Income Relational Schema and Row Level Security
The database SHALL provide `public.on_catalog`, `public.on_snapshots`, and `public.on_positions` tables with Row Level Security enabled, preserving public read-only access for market data while restricting personal holdings exclusively to authenticated sessions.

#### Scenario: Public read access to market catalog and daily snapshots
- **WHEN** an unauthenticated (`anon`) client queries `public.on_catalog` or `public.on_snapshots`
- **THEN** PostgreSQL permits `SELECT` operations while rejecting any `INSERT`, `UPDATE`, or `DELETE` attempts

#### Scenario: Strict authenticated privacy on personal ON positions
- **WHEN** an unauthenticated (`anon`) client attempts to `SELECT`, `INSERT`, `UPDATE`, or `DELETE` on `public.on_positions`
- **THEN** PostgreSQL rejects or returns zero rows via RLS policies scoped strictly to the `authenticated` role

#### Scenario: Authenticated operator manages personal ON positions
- **WHEN** an authenticated operator executes `SELECT`, `INSERT`, `UPDATE`, or `DELETE` on `public.on_positions` with valid `nominals > 0`, `avg_price_usd > 0`, and `status` in `('OPEN', 'CLOSED')`
- **THEN** PostgreSQL permits the operation and enforces foreign-key integrity against `public.on_catalog(ticker_d)`

#### Scenario: Percentage storage convention for rates and yields
- **WHEN** `coupon_rate` (in `on_catalog`), `tir`, `parity`, `pct_change` (in `on_snapshots`), or `purchase_tir` (in `on_positions`) are persisted
- **THEN** they are stored in percentage units (e.g., `8.5` represents `8.5%`)

### Requirement: Idempotent Curated Catalog Seeding
The system SHALL maintain a version-controlled curated catalog of liquid Argentine ONs (15–25 instruments) and synchronize it idempotently into `public.on_catalog` via upsert on `ticker_d`.

#### Scenario: Re-running catalog seed synchronization
- **WHEN** the catalog sync executes multiple times with the same or updated seed file
- **THEN** existing records matching `ticker_d` are updated in place without creating duplicates, and new instruments are inserted

### Requirement: Daily Market Data Ingestion from Data912
The system SHALL fetch live Argentine corporate bond quotes (`GET https://data912.com/live/arg_corp`) and reference MEP (`GET https://data912.com/live/mep`, prioritizing `AL30`) once per daily run, compute valuation metrics for each active catalog instrument, and upsert daily rows into `public.on_snapshots` keyed by `(date, ticker_d)`.

#### Scenario: Matching D and O species and computing implied MEP
- **WHEN** an active catalog instrument has valid positive closing prices `c > 0` for both `ticker_d` (USD) and `ticker_o` (ARS) in Data912
- **THEN** the pipeline persists `price_usd`, `price_ars`, `implied_mep = price_ars / price_usd`, `mep_ref` (from `AL30`), `volume` (`v`), `q_op`, `pct_change`, and all calculated math metrics (`tir`, `parity`, `accrued_interest`, `residual_value`, `technical_value`, `modified_duration`, `next_payment_date`) into `public.on_snapshots`

#### Scenario: Instrument with zero or missing closing price
- **WHEN** an active catalog instrument is absent from `arg_corp` or reports `c <= 0` for `ticker_d`
- **THEN** the pipeline still persists the daily snapshot row with `price_usd = null`, `tir = null`, `parity = null`, and `modified_duration = null` without aborting the batch for remaining instruments

#### Scenario: Idempotent daily snapshot re-execution
- **WHEN** the daily pipeline runs more than once on the same calendar date
- **THEN** `public.on_snapshots` upserts on `(date, ticker_d)` updating existing rows without duplicate-key errors

#### Scenario: Numeric sanitization before persistence
- **WHEN** any computed or fetched numeric field evaluates to `NaN` or `Infinity`
- **THEN** the pipeline converts it to `null` before sending the payload to Supabase

### Requirement: Isolated Daily Pipeline Orchestration
The CI/CD daily workflow SHALL execute the Fixed Income pipeline independently of the US Equities pipeline so that an outage in one data source (`yfinance` or `data912.com`) does not prevent the other from completing.

#### Scenario: Equities pipeline fails while Fixed Income succeeds
- **WHEN** the US Equities step fails during the scheduled GitHub Actions run
- **THEN** the Fixed Income step still executes and persists daily ON snapshots to Supabase

#### Scenario: Fixed Income pipeline fails while Equities succeeds
- **WHEN** `data912.com` is unreachable or returns an error during the scheduled run
- **THEN** the Fixed Income step logs the error without breaking the US Equities step or the frontend build/deploy steps
