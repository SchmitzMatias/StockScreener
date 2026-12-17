# Proposal

## Why

Phase A (`fixed-income-backend`) established the Supabase tables (`on_catalog`, `on_snapshots`, `on_positions`), bond math engine, and automated Data912 ingestion pipeline, but StockScreener's React frontend still exposes only US Equities (`kotegawa`, `turtle`, `garp`). Phase B turns the web app into a dual-asset portal (**Renta Variable** + **Renta Fija**) optimized for widescreen cockpit viewing (32" monitor) so the operator can inspect daily Argentine ON yields/parities, track private positions with rotation signals, and visualize upcoming USD coupon/amortization cashflows directly in the browser.

## What Changes

- **Dual-Module Shell & Shared Auth Session (`App.tsx`, `Header.tsx`, `Dashboard.tsx`)**:
  - Lift Supabase Auth `session` management from `Dashboard.tsx` up to `App.tsx` so switching between **Renta Variable** and **Renta Fija** preserves the operator session seamlessly.
  - Add a top-level module switcher (**Renta Variable** | **Renta Fija**) in `Header.tsx` Card 1.
  - Render contextual Fixed Income KPI cards in `Header.tsx` when `fixed_income` is active (Reference MEP `AL30`, Average Radar TIR, Active Portfolio USD Value when authenticated, and Latest ON Snapshot Date) while keeping Equities cards 100% unchanged when `equities` is active.
- **Client-Side XIRR Utility (`frontend/src/lib/onMath.ts`)**:
  - Implement pure-TypeScript T+1 settlement + XIRR (`calculatePurchaseTir`) matching the backend convention so the Position Entry Form displays a live `purchase_tir` preview and persists it directly to `public.on_positions`.
- **Fixed Income Widescreen Cockpit (`frontend/src/components/FixedIncome/`)**:
  - **2-column cockpit layout** (`lg:grid-cols-12`: 7 cols left for Market Radar, 5 cols right stacked for Position Tracker + Cashflow Calendar, responsive stacking on smaller screens).
  - **Market Radar (`OnRadarTable.tsx`)**: Sortable table (TIR, Parity, Modified Duration, Volume, Next Payment) with Law filter (`Todas | NY | ARG`) and ticker/issuer search, joining `on_catalog` with the latest `on_snapshots` date, plus `+ Cargar` Quick-Add action when authenticated.
  - **Position Tracker (`OnPositionTracker.tsx` + `CloseOnPositionModal.tsx`)**: Operator login gate when unauthenticated (reusing single-operator Supabase Auth), inline/collapsible entry form with Quick-Add pre-fill and live `purchase_tir` calculation, open positions table comparing `TIR Compra` vs `TIR Mercado` (rotation delta) + USD PnL + `Cerrar` modal (`exit_date`, `exit_price_usd`, `notes`), and closed positions history sub-tab (no delete button).
  - **Cashflow Calendar (`OnCashflowCalendar.tsx`)**: Monthly stacked `recharts` BarChart (Coupons vs. Amortizations in USD) plus chronological upcoming payment table derived from open `on_positions` × `on_catalog.cashflows`.

## Capabilities

### New Capabilities

- `fixed-income-dashboard`: Dual-module navigation with shared Supabase session, contextual Fixed Income header KPIs, sortable/filterable ON Market Radar, authenticated Position Tracker (Quick-Add, live XIRR `purchase_tir`, rotation comparison, close modal), and USD Cashflow Calendar visualization.

### Modified Capabilities

<!-- None: Existing Equities views, strategies, and Trading Journal workflows remain intact. -->

## Impact

- **Modified Frontend Files**: `frontend/src/App.tsx`, `frontend/src/components/Header.tsx`, `frontend/src/components/Dashboard/Dashboard.tsx` (only accepting lifted `session` prop).
- **New Frontend Files**: `frontend/src/lib/onMath.ts`, `frontend/src/components/FixedIncome/` (`FixedIncomeDashboard.tsx`, `OnRadarTable.tsx`, `OnPositionTracker.tsx`, `CloseOnPositionModal.tsx`, `OnCashflowCalendar.tsx`, `types.ts`).
- **Dependencies**: Zero new npm packages (uses existing `@supabase/supabase-js`, `recharts`, `lucide-react`, Tailwind CSS v4).
- **Backend / Database**: Zero changes (consumes `public.on_catalog`, `public.on_snapshots`, and `public.on_positions` created in `fixed-income-backend`).
