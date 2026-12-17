# Tasks

## 1. Database Schema & Package Scaffolding

- [x] 1.1 Create `backend/fixed_income/__init__.py` and `backend/fixed_income/schema.sql` defining `public.on_catalog`, `public.on_snapshots`, and `public.on_positions` with percentage-unit columns (`coupon_rate`, `tir`, `parity`, `pct_change`, `purchase_tir`), strict RLS policies (`on_catalog`/`on_snapshots` public `SELECT`; `on_positions` `TO authenticated` for `SELECT`/`INSERT`/`UPDATE`/`DELETE`), indexes, and `NOTIFY pgrst, 'reload schema'`; verify SQL syntax and idempotency (`IF NOT EXISTS`, `DROP POLICY IF EXISTS`) by reviewing the script against `design.md`.

## 2. Pure-Python Bond Math Engine

- [x] 2.1 Implement `backend/fixed_income/on_math.py` with T+1 Mon–Fri settlement date resolution, residual value (`VR`), proportional accrued interest (`AI`), technical value (`VT`), parity (%), annualized XIRR/TIR (%) via Newton-Raphson with bisection fallback in `[-0.95, 5.0]`, Modified Duration, next payment date, and `calculate_purchase_tir` helper; verify module imports cleanly with `python -c "import fixed_income.on_math"` from `backend/`.
- [x] 2.2 Add unit tests in `backend/fixed_income/test_on_math.py` covering weekday/Friday T+1 settlement, ex-coupon cutoff, bullet vs. partially amortized bonds (`VR < 100`), positive and negative TIR convergence, historical purchase TIR, missing/zero prices, matured bonds, and `< 3` days to maturity; verify all tests pass with `python -m unittest discover -s fixed_income -p "test_*.py" -v` from `backend/`.

## 3. Curated Seed Catalog & Data912 Pipeline

- [x] 3.1 Create `backend/fixed_income/catalog_seed.json` with 15–25 liquid Argentine ONs (including top-volume issuers such as YPF, Vista, Pampa, Telecom, IRSA, Pan American, TGS, Genneia, Loma Negra, Arcor) with `ticker_d`, `ticker_o`, `issuer`, `sector`, `law`, `issue_date`, `maturity_date`, `coupon_rate` (percentage), `coupon_frequency`, and `cashflows` per 100 original VN; verify JSON structure and cashflow integrity (`sum(amortization) <= 100`, valid ISO dates) with a validation test in `backend/fixed_income/test_on_loader.py`.
- [x] 3.2 Implement `backend/fixed_income/on_loader.py` to: (a) idempotently upsert `catalog_seed.json` into `on_catalog` (with `--seed-only` CLI option), (b) fetch `https://data912.com/live/arg_corp` and `https://data912.com/live/mep` (`AL30` reference) with timeout and retry, (c) compute metrics via `on_math.py` and implied MEP (`price_ars / price_usd`), (d) sanitize `NaN`/`Inf` to `None`, and (e) upsert daily rows into `on_snapshots` on `(date, ticker_d)` without aborting on missing/zero prices; verify with mocked unit tests in `backend/fixed_income/test_on_loader.py` passing via `python -m unittest discover -s fixed_income -p "test_*.py" -v`.

## 4. CI/CD Isolation & End-to-End Verification

- [x] 4.1 Update `.github/workflows/daily_run.yml` to add `continue-on-error: true` to the existing `data_loader.py` step and add an independent `Ejecutar motor de Renta Fija (ONs)` step (`python -m fixed_income.on_loader`) with `continue-on-error: true` and Supabase secrets; verify YAML validity and confirm zero changes to equity files (`git diff --name-only` shows no edits to `data_loader.py`, `scoring_engine.py`, `turtle_engine.py`, `garp_engine.py`, or `technical_analysis.py`).
- [x] 4.2 Run the full Fixed Income test suite and execute a dry-run / live smoke check of `on_loader.py` (once `schema.sql` is applied in Supabase) verifying `on_catalog` and `on_snapshots` populate cleanly with realistic TIR, Parity, and Modified Duration values.
