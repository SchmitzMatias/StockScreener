# Design

## Context

See `proposal.md` for motivation and scope. The frontend is a React 19 + TypeScript + Vite 8 + Tailwind CSS v4 SPA (`#070b12` background, `#0e1626` panel, `#10b981` accent, `#f43f5e` danger) that connects directly to Supabase via `@supabase/supabase-js` and already bundles `recharts` (`^3.10.1`) and `lucide-react`.

Currently, `App.tsx` owns only `activeStrategy` (`kotegawa | turtle | garp`), while Supabase Auth `session` lives inside `Dashboard.tsx`. Backend tables (`on_catalog`, `on_snapshots`, `on_positions`) are already designed and implemented in `fixed-income-backend`, with percentage units for rates/yields and strict `authenticated`-only RLS on `on_positions`.

## Goals / Non-Goals

**Goals:**
- Deliver a widescreen-optimized (32" monitor) 2-column Fixed Income cockpit (`lg:grid-cols-12`: 7 cols Radar / 5 cols Tracker + Calendar) that collapses cleanly on smaller viewports.
- Lift `session` to `App.tsx` so authentication persists across **Renta Variable** <-> **Renta Fija** switches without modifying Equities logic.
- Match backend T+1 XIRR math in pure TypeScript (`frontend/src/lib/onMath.ts`) for instant `purchase_tir` previews and persistence.
- Add zero new npm dependencies.

**Non-Goals:**
- Editing or deleting `on_positions` rows (user explicitly chose Create + Close only).
- Historical TIR/price charting per individual ON (can be added in a future iteration using `on_snapshots` history).
- Backend or database schema modifications.

## Decisions

### 1. Shared Session & Module State in `App.tsx`
- **Decision**: Lift `session: Session | null` (`supabase.auth.getSession()` + `onAuthStateChange`) and `activeModule: 'equities' | 'fixed_income'` into `App.tsx`. Pass `session` as a prop to both `Dashboard` (Equities) and `FixedIncomeDashboard`, and pass `activeModule` + `fixedIncomeHeaderStats` to `Header`.
- **Rationale**: Prevents unmounting `Dashboard` from dropping auth state and keeps `Header` synchronized with whichever module is active.

### 2. Contextual Header Cards (`Header.tsx`)
- **Decision**: Keep the 5-card grid in `Header.tsx`. In Card 1, add a compact top-level toggle (**Renta Variable** | **Renta Fija**). When `activeModule === 'equities'`, render the existing strategy selector (`Kotegawa | Turtle | GARP`) and SPY/VIX/SMA20/Cron cards untouched. When `activeModule === 'fixed_income'`, render 4 Fixed Income metric cards:
  1. **Dólar MEP (AL30)**: `mep_ref` from latest snapshot.
  2. **TIR Promedio Radar**: average of valid positive/finite `tir` values across active ONs.
  3. **Cartera ONs (USD)**: sum of `(nominals / 100) * price_usd` for `OPEN` positions when authenticated (or `"Bloqueado"` badge when anonymous).
  4. **Última Corrida ONs**: latest `on_snapshots.date`.

### 3. Latest-Date Snapshot Fetching Strategy
- **Decision**: Query `on_catalog` (`.eq('is_active', true)`) and the single latest `date` from `on_snapshots` (`.select('date').order('date', { ascending: false }).limit(1).maybeSingle()`), then fetch all `on_snapshots` rows for that exact `date`. When `session` is present, also fetch `on_positions` ordered by `purchase_date DESC`.
- **Rationale**: Guarantees clean latest-day joins even after months of daily snapshots, avoids arbitrary `.limit()` truncation, and gracefully handles an empty table before the first `on_loader.py` run.

### 4. Client-Side Pure-TypeScript XIRR (`frontend/src/lib/onMath.ts`)
- **Decision**: Port the T+1 Mon–Fri settlement + Newton-Raphson/bisection XIRR solver from `backend/fixed_income/on_math.py` into `frontend/src/lib/onMath.ts` (~75 lines, zero dependencies), returning `purchase_tir` in percentage units (e.g., `8.25`).
- **Rationale**: Gives real-time `purchase_tir` feedback in the entry form and ensures `on_positions.purchase_tir` is populated immediately on `INSERT` without needing a REST backend.

### 5. Dedicated `OnRadarTable.tsx` vs. Extending `DataTable.tsx`
- **Decision**: Build a dedicated `OnRadarTable.tsx` under `frontend/src/components/FixedIncome/` with clickable column sort (`tir`, `parity`, `modified_duration`, `volume`, `next_payment_date`), law filter pills (`Todas | NY | ARG`), and text search (`ticker_d` / `issuer`), leaving `Dashboard/DataTable.tsx` completely untouched.
- **Rationale**: Zero risk of regression in Equities tables and full control over Fixed Income formatting (badges for NY/ARG law, implied MEP delta, rotation highlights).

### 6. Cashflow Calendar Derivation (`OnCashflowCalendar.tsx`)
- **Decision**: Compute upcoming cashflow events client-side from `openPositions` × `catalogByTicker[pos.ticker_d].cashflows` where `cf.date > todayISO`:
  - `interestUsd = (pos.nominals / 100) * cf.interest`
  - `amortizationUsd = (pos.nominals / 100) * cf.amortization`
  - Aggregate by `YYYY-MM` (next 12 months) into a stacked `recharts` `BarChart` (`ResponsiveContainer`, green `#10b981` for Coupons, indigo/cyan `#38bdf8` for Amortizations) and render a scrollable chronological list underneath.

## Risks / Trade-offs

- **[Risk] Empty `on_snapshots` before user runs `schema.sql` / `on_loader.py`** → Mitigation: Detect missing/empty data (or PostgREST table-not-found error) and render a friendly setup banner instead of a crash.
- **[Risk] `on_positions` query returns 401/empty when unauthenticated due to strict RLS** → Mitigation: Only query `public.on_positions` when `Boolean(session)` is true; clear positions state immediately on `signOut`.
- **[Risk] Slight rounding difference (< 0.01%) between Python and JS floating-point XIRR** → Mitigation: Use identical T+1 day-count (`days / 365`) and `1e-9` tolerance in both `on_math.py` and `onMath.ts`.
