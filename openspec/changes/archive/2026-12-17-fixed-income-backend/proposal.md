# Proposal

## Why

StockScreener currently covers US equities only (Kotegawa, Turtle, and GARP strategies via `yfinance`). Adding an independent Fixed Income module for Argentine Corporate Bonds (*Obligaciones Negociables* — ONs) turns the platform into a dual-asset portal (Equities + Fixed Income) with daily yield/parity analytics, a private position tracker, and future cashflow visibility. Phase A establishes the backend math engine, Supabase schema + RLS, and automated daily data pipeline without touching any existing equity strategy code.

## What Changes

- **Supabase Schema & Security (`on_catalog`, `on_snapshots`, `on_positions`)**:
  - Create `public.on_catalog` (public read, `service_role` write) to store curated ON technical sheets and scheduled `cashflows` (JSONB per 100 original VN).
  - Create `public.on_snapshots` (public read, `service_role` write) with composite primary key `(date, ticker_d)` to store daily prices (`USD` and `ARS`), implied/reference MEP, TIR (%), Parity (%), accrued interest, residual/technical value, Modified Duration, volume, trade count (`q_op`), and next payment date.
  - Create `public.on_positions` with strict `authenticated`-only RLS (`SELECT`, `INSERT`, `UPDATE`, `DELETE`) so personal nominals, entry prices, and brokers remain completely private.
- **Curated Seed Catalog (`backend/fixed_income/catalog_seed.json`)**:
  - Version a curated seed list (~15–25 liquid Argentine ONs) synced idempotently into `on_catalog` via `upsert`.
- **Pure-Python Bond Math Engine (`backend/fixed_income/on_math.py`)**:
  - Implement T+1 settlement (Mon–Fri business day), residual value, proportional accrued interest, technical value, parity (%), XIRR/TIR (%, Newton-Raphson with bisection fallback), Modified Duration, and next payment date using BYMA's dirty-price-per-100-original-VN convention.
- **Daily Fixed Income Pipeline (`backend/fixed_income/on_loader.py`)**:
  - Fetch live corporate bond quotes from `GET https://data912.com/live/arg_corp` and reference MEP (`AL30`) from `GET https://data912.com/live/mep`, compute daily analytics, sanitize numerical values, and upsert into `on_snapshots`.
- **Isolated CI/CD Orchestration (`.github/workflows/daily_run.yml`)**:
  - Run `on_loader.py` as an independent step alongside `data_loader.py` with `continue-on-error: true` on each data-loader step so failures in `yfinance` and `data912.com` never block each other.

## Capabilities

### New Capabilities

- `fixed-income-math`: Pure-Python financial valuation engine for Argentine ONs (T+1 settlement, residual value, accrued interest, technical value, parity, XIRR/TIR in percentage, Modified Duration, and next payment date) handling partial amortizations, ex-coupon dates, negative yields, and missing prices.
- `fixed-income-pipeline`: Supabase relational persistence (`on_catalog`, `on_snapshots`, `on_positions`) with strict RLS, idempotent catalog seed synchronization, daily Data912 ingestion (`arg_corp` and `mep`), and isolated GitHub Actions execution.

### Modified Capabilities

<!-- None: Existing equity pipelines, specs, and tables remain 100% untouched. -->

## Impact

- **New Backend Package**: `backend/fixed_income/` (`__init__.py`, `on_math.py`, `on_loader.py`, `catalog_seed.json`, plus unit tests).
- **Database**: New SQL migration script for `public.on_catalog`, `public.on_snapshots`, and `public.on_positions` + RLS policies + PostgREST schema reload.
- **CI/CD**: Minor update to `.github/workflows/daily_run.yml` to add the isolated Fixed Income step.
- **External APIs**: Read-only HTTP GET calls to `https://data912.com/live/arg_corp` and `https://data912.com/live/mep`.
- **Dependencies**: Zero new heavy Python dependencies (uses pure Python stdlib + `httpx` already installed by `supabase`).
- **Out of Scope (Phase B)**: Frontend UI components, module switcher in `Header.tsx`/`App.tsx`, Radar table, Position Tracker CRUD UI, and Cashflow Calendar views.
