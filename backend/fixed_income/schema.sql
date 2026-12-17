-- ============================================================================
-- StockScreener — Fixed Income Module (Argentine Corporate Bonds / ONs)
-- Idempotent PostgreSQL / Supabase schema migration + strict RLS policies
-- ============================================================================
-- Conventions:
--   * Prices (price_usd, price_ars, avg_price_usd, exit_price_usd) and cashflows
--     are expressed per 100 original VN (BYMA dirty-price convention).
--   * Rates and yields (coupon_rate, tir, purchase_tir, parity, pct_change)
--     are stored in percentage units (e.g., 8.5 = 8.5%).
--   * on_catalog and on_snapshots: public read-only (anon + authenticated),
--     writes via service_role only.
--   * on_positions: strictly authenticated-only for SELECT, INSERT, UPDATE, DELETE.
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.on_catalog (
    ticker_d          TEXT PRIMARY KEY,
    ticker_o          TEXT,
    issuer            TEXT NOT NULL,
    sector            TEXT,
    law               TEXT NOT NULL CHECK (law IN ('NY', 'ARG')),
    issue_date        DATE NOT NULL,
    maturity_date     DATE NOT NULL,
    coupon_rate       NUMERIC(8,4) NOT NULL,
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
    tir               NUMERIC(8,4),
    parity            NUMERIC(8,4),
    accrued_interest  NUMERIC(10,4),
    residual_value    NUMERIC(10,4),
    technical_value   NUMERIC(10,4),
    modified_duration NUMERIC(8,4),
    volume            NUMERIC(16,2),
    q_op              INTEGER,
    pct_change        NUMERIC(8,4),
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
    purchase_tir      NUMERIC(8,4),
    broker            TEXT,
    status            TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSED')),
    exit_date         DATE,
    exit_price_usd    NUMERIC(10,4),
    notes             TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Enable Row Level Security
ALTER TABLE public.on_catalog   ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.on_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.on_positions ENABLE ROW LEVEL SECURITY;

-- Public read-only access for market catalog and daily snapshots
DROP POLICY IF EXISTS "on_catalog_public_read" ON public.on_catalog;
CREATE POLICY "on_catalog_public_read"
    ON public.on_catalog
    FOR SELECT
    USING (true);

DROP POLICY IF EXISTS "on_snapshots_public_read" ON public.on_snapshots;
CREATE POLICY "on_snapshots_public_read"
    ON public.on_snapshots
    FOR SELECT
    USING (true);

-- Strict authenticated-only CRUD for personal ON positions
DROP POLICY IF EXISTS "on_positions_auth_select" ON public.on_positions;
CREATE POLICY "on_positions_auth_select"
    ON public.on_positions
    FOR SELECT
    TO authenticated
    USING (true);

DROP POLICY IF EXISTS "on_positions_auth_insert" ON public.on_positions;
CREATE POLICY "on_positions_auth_insert"
    ON public.on_positions
    FOR INSERT
    TO authenticated
    WITH CHECK (true);

DROP POLICY IF EXISTS "on_positions_auth_update" ON public.on_positions;
CREATE POLICY "on_positions_auth_update"
    ON public.on_positions
    FOR UPDATE
    TO authenticated
    USING (true)
    WITH CHECK (true);

DROP POLICY IF EXISTS "on_positions_auth_delete" ON public.on_positions;
CREATE POLICY "on_positions_auth_delete"
    ON public.on_positions
    FOR DELETE
    TO authenticated
    USING (true);

-- Reload PostgREST schema cache
NOTIFY pgrst, 'reload schema';
