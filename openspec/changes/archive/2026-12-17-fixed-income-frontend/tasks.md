# Tasks

## 1. Types & Client-Side Bond Math

- [x] 1.1 Create `frontend/src/components/FixedIncome/types.ts` defining TypeScript interfaces for `OnCatalogItem`, `OnCashflow`, `OnSnapshot`, `OnRadarRow`, `OnPosition`, `FixedIncomeHeaderStats`, and `ModuleType`; verify zero TypeScript errors via `npx tsc --noEmit` from `frontend/`.
- [x] 1.2 Create `frontend/src/lib/onMath.ts` implementing T+1 Mon–Fri settlement date resolution and pure-TypeScript XIRR (`calculatePurchaseTir`, returning percentage units with Newton-Raphson + bisection fallback in `[-0.95, 5.0]`) matching `backend/fixed_income/on_math.py`; verify type-checking via `npx tsc --noEmit` and a quick Node/ts sanity check against known coupon/yield fixtures.

## 2. Dual-Module Shell & Shared Auth Session

- [x] 2.1 Lift Supabase Auth `session` management (`getSession` + `onAuthStateChange`) and `activeModule: 'equities' | 'fixed_income'` into `frontend/src/App.tsx`, updating `frontend/src/components/Dashboard/Dashboard.tsx` to receive `session` as a prop without altering Equities behavior; verify Equities renders and compiles cleanly via `npx tsc --noEmit`.
- [x] 2.2 Update `frontend/src/components/Header.tsx` to add the **Renta Variable** | **Renta Fija** module toggle in Card 1 and render contextual Fixed Income KPI cards (Dólar MEP AL30, TIR Promedio Radar, Cartera ONs USD / Bloqueado, Última Corrida ONs) when `activeModule === 'fixed_income'`, keeping Equities cards 100% intact when `activeModule === 'equities'`; verify via `npx tsc --noEmit`.

## 3. Fixed Income Widescreen Cockpit Components

- [x] 3.1 Create `frontend/src/components/FixedIncome/OnRadarTable.tsx` with sortable columns (`TIR`, `Paridad`, `Mod. Duration`, `Volumen`, `Próx. Pago`), Law filter pills (`Todas | NY | ARG`), ticker/issuer search input, implied MEP display, and `+ Cargar` Quick-Add action button when authenticated; verify via `npx tsc --noEmit`.
- [x] 3.2 Create `frontend/src/components/FixedIncome/CloseOnPositionModal.tsx` and `frontend/src/components/FixedIncome/OnPositionTracker.tsx` with single-operator Supabase Auth login gate when unauthenticated, inline entry form (supporting Quick-Add pre-fill and live `purchase_tir` preview via `onMath.ts`), Open Positions table (comparing `TIR Compra` vs `TIR Mercado` rotation delta, USD value, unrealized PnL %, and `Cerrar` action without delete), and Closed Positions history sub-tab; verify via `npx tsc --noEmit`.
- [x] 3.3 Create `frontend/src/components/FixedIncome/OnCashflowCalendar.tsx` computing future USD coupon and amortization payments from open `on_positions` × `on_catalog.cashflows`, rendering a monthly stacked Recharts `BarChart` (Coupons vs. Amortizations), 12-month projected USD total, and chronological upcoming payment table (with clear empty state when unauthenticated or no open positions); verify via `npx tsc --noEmit`.
- [x] 3.4 Create `frontend/src/components/FixedIncome/FixedIncomeDashboard.tsx` orchestrating latest-date `on_snapshots` + `on_catalog` + authenticated `on_positions` fetching, lifting `FixedIncomeHeaderStats` to `App.tsx`, and rendering the 2-column widescreen cockpit (`lg:grid-cols-12`: 7 cols Radar left, 5 cols Tracker + Calendar stacked right) with graceful empty/setup states; wire it into `App.tsx`.

## 4. Build & Integration Verification

- [x] 4.1 Run `npm run build` in `frontend/` and verify zero TypeScript/Vite build errors, and confirm `git diff --name-only` shows zero edits to backend files or existing Equities strategy logic.
