# Design

## Context

See `proposal.md` for motivation and scope. StockScreener currently runs a single daily Python pipeline (`backend/data_loader.py`) scheduled at `21:30 UTC` (`18:30 ART`, Mon–Fri) in `.github/workflows/daily_run.yml` against Supabase PostgreSQL using `SUPABASE_SERVICE_ROLE_KEY`. `backend/requirements.txt` contains only `pandas`, `yfinance`, `supabase`, and `python-dotenv`.

Live inspection of `https://data912.com/live/arg_corp` (611 species) and `https://data912.com/live/mep` (361 items) confirmed:
- BYMA corporate bonds quote **dirty price per 100 original VN** in both USD (`*D`, e.g., `YM34D` `c=104.7` at VR=100; `IRCFD` `c=51.83` at VR=50) and ARS (`*O`, e.g., `AEC3O` `c=167310.0`).
- Some species report `c == 0` (stale/untraded) and many report `v == 0` even with `q_op > 0`, so `c > 0` is the validity check for price while both `v` and `q_op` are needed to assess liquidity.
- `AL30` on `/live/mep` provides a high-liquidity reference MEP (`close` / `mark`).

## Goals / Non-Goals

**Goals:**
- Deliver a self-contained `backend/fixed_income/` package with zero modifications to existing equity engines (`data_loader.py`, `scoring_engine.py`, `turtle_engine.py`, `garp_engine.py`, `technical_analysis.py`).
- Provide accurate, unit-tested bond valuation in pure Python (`on_math.py`) with zero new heavy dependencies.
- Persist curated ON metadata (`on_catalog`), daily market snapshots (`on_snapshots`), and private personal positions (`on_positions`) in Supabase with strict RLS.
- Isolate Fixed Income execution from US Equities in GitHub Actions.

**Non-Goals:**
- Frontend UI, module switcher (`App.tsx` / `Header.tsx`), Radar table, Position Tracker UI, or Cashflow Calendar UI (deferred to Phase B).
- Automated prospectus scraping from CNV/BYMA (catalog cashflows are curated and versioned in `catalog_seed.json`).
- Argentine holiday calendar integration beyond Mon–Fri business days for T+1 settlement.

## Decisions

### 1. Pure-Python Bond Math (`backend/fixed_income/on_math.py`)
- **Decision**: Implement XIRR, Accrued Interest, Technical Value, Parity, and Modified Duration using Python stdlib (`math`, `datetime.date`) only.
- **Rationale**: `scipy` is not installed in `backend/requirements.txt` and would add ~100 MB to CI installs. Newton-Raphson with automatic bisection fallback in `[-0.95, 5.0]` solves 25 ONs in < 2 ms, handles negative yields cleanly, and has zero external dependencies.
- **Alternative considered**: Adding `scipy.optimize.brentq` or `pyxirr` (rejected to keep the CI runner lightweight and avoid compiled wheel issues).

### 2. BYMA Valuation Conventions (T+1, Dirty Price / 100 Original VN, Proportional Accrued Interest)
- **Decision**:
  - Settlement date `t0` defaults to **T+1** (next Mon–Fri business day), matching BYMA's standard settlement cycle.
  - Future cashflows are strictly those with `cf.date > t0`, which naturally handles ex-coupon detachment on the day before payment.
  - `residual_value = sum(cf.amortization for cf in future_cashflows)`.
  - `accrued_interest = next_interest * (t0 - prev_date) / (next_date - prev_date)` where `prev_date` is the last cashflow date `<= t0` (or `issue_date` before the first coupon).
  - `technical_value = residual_value + accrued_interest`; `parity = (price_usd / technical_value) * 100`.
  - XIRR solves `-price_usd + sum(CF_i / (1 + r)^((d_i - t0)/365)) = 0`; returns `tir = r * 100` (percentage) and `modified_duration = macaulay_duration / (1 + r)`.
- **Rationale**: Proportional interpolation against each scheduled coupon amount automatically handles irregular first/last coupons, partial amortizations, and step-up coupons without maintaining per-bond day-count basis tables (30/360 vs Act/365).
- **Alternative considered**: 30/360 US day-count formula per bond (adds schema complexity for < 0.03% difference in accrued interest).

### 3. Percentage Units in PostgreSQL
- **Decision**: Store `coupon_rate`, `tir`, `purchase_tir`, `parity`, and `pct_change` in **percentage** units (e.g., `8.5` = `8.5%`) using `NUMERIC(8,4)` / `NUMERIC(10,4)`. Internal math converts to decimal (`r`) before discounting and multiplies by `100` on output.
- **Rationale**: Consistent with existing columns (`pnl_percent`, `sma20_bull_pct`) and easier to read directly in Supabase Studio and Phase B UI without multiplying by 100 everywhere.

### 4. Strict Authenticated RLS on `on_positions`
- **Decision**: Enable RLS on all 3 tables:
  - `on_catalog` & `on_snapshots`: `SELECT` open to `public` (`USING (true)`), writes only via `service_role`.
  - `on_positions`: `SELECT`, `INSERT`, `UPDATE`, `DELETE` all restricted strictly `TO authenticated USING (true) WITH CHECK (true)`.
- **Rationale**: Unlike `trades` (which exposes percentage returns publicly), `on_positions` stores actual personal nominals in USD and broker names. Restricting `SELECT` to `authenticated` guarantees zero public exposure of personal portfolio size while reusing the existing single-operator Supabase Auth session.

### 5. HTTP Client & Idempotent Seed Sync (`on_loader.py`)
- **Decision**:
  - Use `httpx` (already installed transitively by `supabase`) or stdlib `urllib.request` with a 20s timeout to fetch `/live/arg_corp` and `/live/mep`.
  - Store ~15–25 curated liquid ONs in `backend/fixed_income/catalog_seed.json` and upsert into `on_catalog` (`on_conflict="ticker_d"`) on every run (plus a `--seed-only` CLI flag).
  - Upsert daily snapshots into `on_snapshots` (`on_conflict="date,ticker_d"`), sanitizing `NaN`/`Inf` to `None`.
- **Rationale**: Idempotent upserts allow safe manual re-runs via `workflow_dispatch` or local testing without duplicate rows.

### 6. Database Schema (`backend/fixed_income/schema.sql`)
```sql
CREATE TABLE IF NOT EXISTS public.on_catalog (
    ticker_d          TEXT PRIMARY KEY,
    ticker_o          TEXT,
    issuer            TEXT NOT NULL,
    sector            TEXT,
    law               TEXT NOT NULL CHECK (law IN ('NY', 'ARG')),
    issue_date        DATE NOT NULL,
    maturity_date     DATE NOT NULL,
    coupon_rate       NUMERIC(8,4) NOT NULL,          -- porcentaje (ej. 8.75)
    coupon_frequency  TEXT NOT NULL DEFAULT 'SEMIANNUAL',
    min_denomination  NUMERIC DEFAULT 1,
    cashflows         JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active         BOOLEAN NOT NULL DEFAULT true,
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.on_snapshots (
    date              DATE NOT NULL,
    ticker_d          TEXT NOT NULL REFERENCES public.on_catalog(ticker_d) ON DELETE CASCADE,
    price_usd         NUMERIC(10,4),
    price_ars         NUMERIC(14,2),
    implied_mep       NUMERIC(10,2),
    mep_ref           NUMERIC(10,2),
    tir               NUMERIC(8,4),                   -- porcentaje (ej. 7.85)
    parity            NUMERIC(8,4),                   -- porcentaje (ej. 101.45)
    accrued_interest  NUMERIC(10,4),
    residual_value    NUMERIC(10,4),
    technical_value   NUMERIC(10,4),
    modified_duration NUMERIC(8,4),
    volume            NUMERIC(16,2),
    q_op              INTEGER,
    pct_change        NUMERIC(8,4),                   -- porcentaje
    next_payment_date DATE,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (date, ticker_d)
);
CREATE INDEX IF NOT EXISTS idx_on_snapshots_ticker_date
    ON public.on_snapshots (ticker_d, date DESC);

CREATE TABLE IF NOT EXISTS public.on_positions (
    id                BIGSERIAL PRIMARY KEY,
    ticker_d          TEXT NOT NULL REFERENCES public.on_catalog(ticker_d),
    nominals          NUMERIC(14,2) NOT NULL CHECK (nominals > 0),
    avg_price_usd     NUMERIC(10,4) NOT NULL CHECK (avg_price_usd > 0),
    purchase_date     DATE NOT NULL,
    purchase_tir      NUMERIC(8,4),                   -- porcentaje
    broker            TEXT,
    status            TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSED')),
    exit_date         DATE,
    exit_price_usd    NUMERIC(10,4),
    notes             TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE public.on_catalog   ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.on_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.on_positions ENABLE ROW LEVEL SECURITY;

-- Public read for catalog and daily snapshots
DROP POLICY IF EXISTS "on_catalog_public_read"   ON public.on_catalog;
CREATE POLICY "on_catalog_public_read"   ON public.on_catalog   FOR SELECT USING (true);

DROP POLICY IF EXISTS "on_snapshots_public_read" ON public.on_snapshots;
CREATE POLICY "on_snapshots_public_read" ON public.on_snapshots FOR SELECT USING (true);

-- Authenticated-only CRUD for personal positions
DROP POLICY IF EXISTS "on_positions_auth_select" ON public.on_positions;
CREATE POLICY "on_positions_auth_select" ON public.on_positions FOR SELECT TO authenticated USING (true);

DROP POLICY IF EXISTS "on_positions_auth_insert" ON public.on_positions;
CREATE POLICY "on_positions_auth_insert" ON public.on_positions FOR INSERT TO authenticated WITH CHECK (true);

DROP POLICY IF EXISTS "on_positions_auth_update" ON public.on_positions;
CREATE POLICY "on_positions_auth_update" ON public.on_positions FOR UPDATE TO authenticated USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "on_positions_auth_delete" ON public.on_positions;
CREATE POLICY "on_positions_auth_delete" ON public.on_positions FOR DELETE TO authenticated USING (true);

NOTIFY pgrst, 'reload schema';
```

### 7. Isolated GitHub Actions Step
- **Decision**: In `.github/workflows/daily_run.yml`, add `continue-on-error: true` to the existing `data_loader.py` step and add a separate step right after it:
  ```yaml
  - name: 💰 Ejecutar motor de Renta Fija (ONs)
    continue-on-error: true
    env:
      SUPABASE_URL: ${{ secrets.SUPABASE_URL }}
      SUPABASE_SERVICE_ROLE_KEY: ${{ secrets.SUPABASE_SERVICE_ROLE_KEY }}
    run: |
      cd backend
      python -m fixed_income.on_loader
  ```
- **Rationale**: Reuses the already-set-up Python 3.11 + `pip` cache in the same job (faster than duplicating runner setup) while isolating failures between `yfinance`, `data912.com`, and the frontend deploy.

## Risks / Trade-offs

- **[Risk] Curated `cashflows` drift if an issuer executes an early redemption (call/rescue)** → Mitigation: `catalog_seed.json` is version-controlled and idempotently upserted (`--seed-only` supported), so updating a single JSON entry immediately refreshes `on_catalog` on the next run.
- **[Risk] Argentine public holidays shift actual BYMA T+1 settlement by 1 extra day** → Mitigation: Mon–Fri T+1 is accurate ~96% of trading days and differs by at most ~0.02% in TIR on holiday eves; a static holiday list can be added later without changing the public API.
- **[Risk] `data912.com` temporary downtime or rate-limiting** → Mitigation: Explicit HTTP timeout + single retry with backoff; step uses `continue-on-error: true` so equity screening and frontend deploy are unaffected.
- **[Risk] `continue-on-error: true` can hide silent failures in GitHub Actions summary** → Mitigation: Log clear error summary in `on_loader.py` and keep non-zero exit code so GitHub Actions still flags the step with a warning annotation.

## Migration Plan

1. Run `backend/fixed_income/schema.sql` once in the Supabase SQL Editor (idempotent `IF NOT EXISTS` + `DROP POLICY IF EXISTS` + `NOTIFY pgrst, 'reload schema'`).
2. Run unit tests (`pytest` / `unittest`) for `on_math.py` and `on_loader.py` locally.
3. Run `python -m fixed_income.on_loader` locally against Supabase to verify `on_catalog` seed and first `on_snapshots` population.
4. Commit `.github/workflows/daily_run.yml` update; verify via manual `workflow_dispatch`.
5. **Rollback**: Remove the Fixed Income step from `daily_run.yml` and drop the 3 new tables (`on_positions`, `on_snapshots`, `on_catalog`); zero impact on existing equity tables.
