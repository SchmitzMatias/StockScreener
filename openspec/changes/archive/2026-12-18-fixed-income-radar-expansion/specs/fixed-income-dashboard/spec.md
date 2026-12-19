# Spec Delta — fixed-income-dashboard

## MODIFIED Requirements

### Requirement: Dual-Module Portal Navigation with Shared Operator Session
The frontend SHALL provide a top-level module switcher (**Renta Variable** | **Renta Fija**) in the header while maintaining a single shared Supabase Auth session across module transitions.

#### Scenario: Switching from Equities to Fixed Income while authenticated
- **WHEN** an authenticated operator switches from **Renta Variable** to **Renta Fija** and back
- **THEN** the active Supabase session persists without requiring re-authentication, and Equities strategies (`Kotegawa`, `Turtle`, `GARP`) remain unaffected

#### Scenario: Contextual Header KPIs for Fixed Income
- **WHEN** the active module is **Renta Fija**
- **THEN** the header displays Fixed Income KPI cards: Reference MEP (`AL30`), Average Radar TIR (%) computed dynamically over the currently filtered Radar rows (excluding extreme outliers with `tir <= 0` or `tir > 40%`) with a subtitle reflecting whether filters are active, Active Portfolio Valuation in USD (or locked indicator when unauthenticated), and Latest ON Snapshot Date

### Requirement: Widescreen Cockpit Layout and Market Radar
The Fixed Income view SHALL render a responsive 2-column widescreen cockpit (Market Radar on the left ~58% width; Position Tracker and Cashflow Calendar stacked on the right ~42% width) displaying active catalog instruments joined with the latest daily snapshot date, with a bounded scrollable table container on mobile viewports.

#### Scenario: Loading latest daily snapshot without mixing prior dates
- **WHEN** the Fixed Income dashboard loads from Supabase
- **THEN** it queries `public.on_catalog` (active entries) and only the rows from `public.on_snapshots` matching the most recent snapshot `date`, caches the payload under a versioned daily cache key (`fi_market_v2`) to prevent stale catalog sizes after upgrades, and renders an informative empty state if no snapshot exists yet

#### Scenario: Sorting and filtering the ON Market Radar
- **WHEN** the user applies law, text search, numeric, categorical, or preset filters, or clicks a sortable column header (`TIR`, `Paridad`, `Mod. Duration`, `Volumen`, `Próx. Pago`, `Ticker`)
- **THEN** the Radar table immediately updates the filtered and sorted rows in memory without re-querying Supabase

#### Scenario: Quick-Add from Market Radar when authenticated
- **WHEN** an authenticated operator clicks `+ Cargar` on an ON row in the Market Radar
- **THEN** the Position Tracker entry form opens pre-populated with that bond's `ticker_d` and current `price_usd`

#### Scenario: Bounded mobile scroll on large Radar lists
- **WHEN** the Market Radar renders ~80+ instruments on a mobile viewport (`< md`)
- **THEN** the table scrolls within a bounded vertical container (`max-h-[70vh]`) with a sticky header so the Position Tracker and Cashflow Calendar below remain reachable without excessive page scrolling

## ADDED Requirements

### Requirement: Client-Side Advanced Radar Filtering and Presets
The Market Radar SHALL provide a compact two-level client-side filter bar supporting numeric thresholds, categorical selectors, 1-click presets, a live match counter, and a clear-all action operating instantaneously over the loaded ON universe.

#### Scenario: Applying numeric and categorical filters
- **WHEN** the user expands the advanced filter panel and sets any combination of minimum `TIR (%)`, maximum `Paridad (%)`, maximum maturity year (`Vto hasta`), maximum `Mod. Duration`, minimum `Volumen`, minimum `Ops` (`q_op`), `Sector`, or amortization scheme (`Bullet` / `Amortizable`)
- **THEN** the table displays only rows satisfying all active criteria, updates the `Mostrando X de Y ONs` counter, displays the active filter count badge, and recalculates the header's `TIR Prom. Radar` KPI over the matching rows

#### Scenario: Toggling 1-click filter presets
- **WHEN** the user clicks a 1-click preset (`Zona Objetivo`, `Bajo la par`, `Cortas <= 2028`, or `Alta Liquidez`)
- **THEN** the corresponding filter thresholds are immediately applied (and visible in the filter state), and clicking the active preset again clears those preset thresholds

#### Scenario: Clearing all active filters
- **WHEN** one or more filters, presets, or search terms are active and the user clicks `Limpiar`
- **THEN** all numeric, categorical, law, preset, and search filters reset to their default unfiltered state and the full ON universe is restored
