# Proposal

## Why

El motor de Tortugas opera hoy con el Sistema 1 (ruptura Donchian de 20 días / salida Donchian de 10 días), que en acciones del S&P 500 genera un exceso de falsas rupturas y salidas prematuras por ruido. Migrar a Sistema 2 puro (ruptura de 55 días / salida de 20 días) filtra tendencias más robustas y deja correr las ganadoras. Como el operador eliminará manualmente todo el historial `strategy = 'turtle'` en Supabase, es el momento de fijar además un contrato de `strategy_props` con claves genéricas que no dependan del tamaño de ventana.

## What Changes

- **Motor de señales (`backend/turtle_engine.py`):** Reemplaza `High_20` / `Low_10` por `High_55` (máximo de las 55 ruedas previas, excluyendo hoy) y `Low_20` (mínimo de las 20 ruedas previas, excluyendo hoy), con las ventanas expuestas como constantes de módulo. `ATR_20` (N), `Avg_Vol_20`, `SMA_200`, el filtro `ATR_20 <= 10.00`, el Stop `2N` y los gatillos de piramidación no cambian.
- **BREAKING – Contrato de `strategy_props` del candidato:** `donchian_high_20` / `donchian_low_10` se reemplazan por `donchian_entry_high`, `donchian_exit_low`, `entry_window: 55` y `exit_window: 20`.
- **BREAKING – Contrato de `strategy_props` del trade Tortuga (mock y real):** `trailing_stop_10d` / `donchian_high_20_entry` se reemplazan por `trailing_stop`, `donchian_entry_high_at_entry` y `turtle_system: "S2"`.
- **Sin compatibilidad legacy:** Ni Python ni TypeScript leen las claves viejas (`_10d`, `_20`). La compatibilidad se resuelve borrando los datos viejos (ver Impact), no con fallbacks en el código.
- **Evaluación de posiciones abiertas (`backend/data_loader.py`):** `evaluate_open_trades` para `turtle` amplía la descarga de `1mo` a `3mo` y calcula el trailing stop con el mínimo de 20 días (requiere ≥ 21 velas). La piramidación (+0.5N hasta 4 unidades) y el Stop `2N` no cambian.
- **Frontend React:** columna `Breakout 20d` → `Breakout 55d` (lee `donchian_entry_high`); etiqueta de salida `Trailing Stop (10d / 2N)` → `Trailing Stop (20d / 2N)`; `PyramidTradeModal` recalcula `new_effective_stop = max(new_stop_2n, trailing_stop)` con etiqueta `Trail 20d`; `TradeEntryForm` siembra `trailing_stop`, `donchian_entry_high_at_entry` y `turtle_system` a partir del candidato.
- **Tests (`backend/test_multi_strategy.py`):** se actualizan para las ventanas 55/20, las claves nuevas y la historia mínima de 21 velas, con un caso que rompe el máximo de 20 días pero no el de 55.

## Capabilities

### New Capabilities

_Ninguna._

### Modified Capabilities

- `turtle-strategy-engine`: el screening de entrada pasa de ruptura Donchian 20d/10d (S1) a 55d/20d (S2), con claves genéricas de candidato y metadata de ventanas.
- `persistence-pipeline`: la evaluación de mocks Tortuga usa una ventana de descarga de `3mo` y un trailing stop Donchian de 20 días persistido como `trailing_stop`; los mocks nuevos se inicializan con `turtle_system: "S2"` y `donchian_entry_high_at_entry`.
- `market-dashboard-view`: la columna Turtle del Top 5 pasa a `Breakout 55d` leyendo `strategy_props.donchian_entry_high`.
- `trading-journal`: la entrada real Tortuga, la etiqueta de cierre y la piramidación manual usan `trailing_stop` (20d) y `turtle_system: "S2"`.

## Impact

- **Código modificado:** `backend/turtle_engine.py`, `backend/data_loader.py`, `backend/test_multi_strategy.py`, `frontend/src/components/Dashboard/DashboardTables.tsx`, `CloseTradeModal.tsx`, `PyramidTradeModal.tsx`, `TradeEntryForm.tsx`.
- **Base de datos (Supabase):** sin cambios de esquema. **Precondición operativa:** antes del primer run con S2, el operador hace un `DELETE` manual de todos los registros `strategy = 'turtle'` en `public.trades` (abiertos, cerrados, mock y reales) y en `public.screener_candidates`. Si queda algún registro viejo, el código no lo va a interpretar bien: los trades tomarían su `stop_loss` como trailing stop y la columna Breakout mostraría `-`.
- **Precondición OpenSpec:** la capacidad `turtle-strategy-engine` y los requisitos Tortuga de `persistence-pipeline` todavía viven en el change `multi-strategy-turtle-backend` (completo, sin archivar). Ese change debe archivarse antes de archivar este, para que los deltas `MODIFIED` encuentren sus requisitos base.
- **Fuera de alcance:** los scripts sueltos `backend/turtle_ar.py`, `turtle_script.py` y `turtle_small.py` (siguen con S1 y el pipeline no los usa); el trailing automático de trades reales (`taken = true`), que hoy no evalúa el backend; el stop 2N, la piramidación, el Portfolio Heat y el ranking por `ATR_Pct`.
