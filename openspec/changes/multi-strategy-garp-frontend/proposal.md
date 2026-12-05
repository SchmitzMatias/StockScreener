# Proposal

## Why

La Fase A (`multi-strategy-garp-backend`) incorporó el motor híbrido **GARP + Pullback (`garp`)** al pipeline diario y a Supabase, pero el dashboard React (`frontend/`) aún solo expone `'kotegawa'` y `'turtle'`. Integrar `'garp'` en el frontend permite visualizar sus candidatos diarios, monitorear el desempeño teórico y registrar/cerrar posiciones reales reutilizando la arquitectura multi-estrategia existente sin duplicar vistas ni romper el layout responsive.

## What Changes

- **Extensión del selector global de estrategias (`Header.tsx`, `DashboardTables.tsx`, `App.tsx`):**
  - Ampliar `StrategyType` a `'kotegawa' | 'turtle' | 'garp'`.
  - Agregar el tercer botón `GARP` al selector segmentado en `Header.tsx` (`[ Kotegawa | Turtle | GARP ]`), asegurando que no haya overflow horizontal en viewports `md` (`768px–1023px`), y mostrar subtítulo acorde (`GARP + Pullback`).
- **Adaptación de columnas y métricas del Dashboard (`Dashboard.tsx`, `DashboardTables.tsx`):**
  - **`Today's top 5` (GARP):** Nuevas columnas `Ticker | Close | Score | P/E · ROE | Stop (-12%)` (más `ACTION` para el operador autenticado), con fallbacks `-` ante valores ausentes.
  - **`Live Positions` y `Theoretical Trades` (Abiertos) para GARP:** Reemplazar la columna `TARGET` por `TRAIL TRIGGER`, mostrando el precio de activación `+15%` mientras `trailing_activated` sea `false` y un badge `Active` con `highest_high` una vez activado; mantener `STOP LOSS` (stop activo) y no renderizar `[+ Unidad]` (exclusivo de `turtle`).
  - **`Closed Trades` (Theoretical & Real Trade History):** Reutilizar `closedTradesColumns` mostrando `SL (SMA200)` en la columna `REASON` cuando `strategy_props?.exit_trigger === 'sma200_break'` para distinguir cierres estructurales por SMA 200 del stop inicial `-12%`.
  - **KPIs de `Theoretical Trades`:** Mostrar `Avg RRR` como `'-'` para `'garp'` (igual que `'turtle'`, ya que carece de Take Profit fijo).
- **Integración en Trading Journal y Modal de Cierre (`TradeEntryForm.tsx`, `CloseTradeModal.tsx`):**
  - **`TradeEntryForm`:** Ocultar completamente el campo `Target` cuando `strategy === 'garp'` y enviar siempre `target: null` en el insert a `public.trades` (alineado con el constraint `check_target_by_strategy` de Supabase). Inicializar el contrato `strategy_props` de GARP en `buildStrategyProps()` (`initial_stop`, `active_stop`, `highest_high`, `trailing_activated: false`, `trailing_activation_price`, `trailing_activation_pct: 15.0`, `trailing_distance_pct: 10.0`, `consecutive_below_sma200: 0`) copiando las métricas fundamentales y `sma_200_at_entry` desde `selectedCandidate` al usar Quick-Add.
  - **`CloseTradeModal`:** Preseleccionar `'TRAILING_STOP'` como `exitReason` por defecto para posiciones `'garp'` (en lugar de `'TP'`) y adaptar la etiqueta de `TRAILING_STOP` según estrategia (ej. `TRAILING_STOP — Trailing Stop (-10%)` para `'garp'` vs. `Trailing Stop (20d / 2N)` para `'turtle'`).
- **Fuera de alcance:** Cambios en el backend (`backend/`), migraciones SQL en Supabase (ya cubiertas por Fase A) o nuevas vistas/rutas fuera del dashboard de 3 columnas.

## Capabilities

### New Capabilities
<!-- Sin nuevas capacidades: se extienden las capacidades existentes del dashboard y trading journal -->

### Modified Capabilities
- `market-dashboard-view`: Ampliar `activeStrategy` y el selector del Header para soportar `'garp'` sin overflow en `md:`, definir las columnas de `Today's top 5` (`P/E · ROE`, `Score`, `Stop (-12%)`) y de posiciones abiertas (`TRAIL TRIGGER` en lugar de `TARGET`), mostrar `SL (SMA200)` en `REASON` cuando `exit_trigger === 'sma200_break'`, y reportar `Avg RRR` como `'-'` para `'garp'`.
- `trading-journal`: Ocultar `Target` y forzar `target: null` al registrar trades reales `'garp'`, inicializar `strategy_props` de GARP (incluyendo copia de fundamentales en Quick-Add), y adaptar el `exitReason` por defecto y la etiqueta de `TRAILING_STOP` en `CloseTradeModal` para `'garp'`.

## Impact

- **Archivos modificados en `frontend/src/`:**
  - `components/Header.tsx`
  - `components/Dashboard/Dashboard.tsx`
  - `components/Dashboard/DashboardTables.tsx`
  - `components/Dashboard/TradeEntryForm.tsx`
  - `components/Dashboard/CloseTradeModal.tsx`
- **Sin cambios en:** `backend/`, esquema de Supabase (requiere que el `ALTER TABLE` de Fase A ya esté aplicado) ni dependencias npm.
