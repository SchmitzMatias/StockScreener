# Design

## Context

El dashboard React (`frontend/src/`) ya está desacoplado en torno a `activeStrategy` (`App.tsx` -> `Header.tsx` + `Dashboard.tsx`), filtrando las consultas de Supabase (`screener_candidates` y `trades`) con `.eq('strategy', activeStrategy)` y delegando la definición de columnas en factorías (`getTop5Columns`, `getLivePositionsColumns` en `DashboardTables.tsx`). Ver [proposal.md](proposal.md) para la motivación y alcance.

Restricciones técnicas observadas:
- El backend de Fase A (`multi-strategy-garp-backend`) persiste candidatos GARP en `public.screener_candidates` con `strategy = 'garp'`, `target = null`, `stop_loss = round(close * 0.88, 2)` y métricas normalizadas en `strategy_props` (`sma_50`, `sma_200`, `rsi_14`, `pe_ratio`, `pe_source`, `roe_pct`, `debt_to_equity`, `revenue_growth_pct`, `initial_stop_pct`, `trailing_activation_pct`, `trailing_distance_pct`).
- En `public.trades`, el constraint `check_target_by_strategy` habilita `strategy = 'garp'` con `target IS NULL`; un `target` numérico no nulo en un trade `'garp'` sería rechazado por PostgreSQL.
- En `Header.tsx`, en el breakpoint `md` (`768px–1023px`), Card 1 ocupa `md:col-span-1` (25% del ancho junto al logo), por lo que un grupo de 3 botones necesita ajuste compacto/flex-wrap para evitar overflow horizontal.

## Goals / Non-Goals

**Goals:**
- Reutilizar al máximo el layout de 3 columnas, `DataTable`, consultas a Supabase y modales existentes sin introducir nuevos componentes ni rutas.
- Garantizar compatibilidad estricta con el contrato `strategy_props` de GARP y con el constraint `target IS NULL` al crear trades reales desde `TradeEntryForm`.
- Mantener la densidad visual de 5 columnas en `Today's top 5` y 5 columnas en `Live Positions` para preservar la legibilidad en el tercio de pantalla.

**Non-Goals:**
- Modificar `backend/`, scripts de pipeline o políticas RLS/constraints de Supabase.
- Implementar piramidación para GARP (permanece exclusiva de `'turtle'`).
- Añadir vistas de detalle de fundamentales o gráficos adicionales fuera de las tablas existentes.

## Decisions

### 1. Extensión de `StrategyType` y factorías de columnas (`DashboardTables.tsx`)
- **Decisión:** Ampliar `StrategyType = 'kotegawa' | 'turtle' | 'garp'`, tipar los campos GARP opcionales en `Top5Candidate.strategy_props`, y añadir dos arreglos de columnas dedicados:
  - `garpTop5Columns`:
    1. `Ticker` (`ticker`)
    2. `Close` (`close_price`, `$XX.XX`)
    3. `Score` (`score`, `XX.XX`)
    4. `P/E · ROE` (`strategy_props.pe_ratio` y `strategy_props.roe_pct`, formateado como e.g. `22.4x · 24.5%` con fallback `-` individual o total si ambos faltan)
    5. `Stop (-12%)` (`stop_loss`, `$XX.XX`)
  - `garpLivePositionsColumns`:
    1. `Ticker` (`ticker`)
    2. `ENTRY DATE` (`entry_date.slice(0, 10)`)
    3. `ACTUAL ENTRY` (`entry_price`, `$XX.XX`)
    4. `TRAIL TRIGGER`: si `strategy_props?.trailing_activated === true`, renderizar badge `Active` (estilo accent) junto a `highest_high` (`$XX.XX` si existe); en caso contrario, mostrar `trailing_activation_price` (`$XX.XX`, o `-` si ausente).
    5. `STOP LOSS` (`stop_loss`, `$XX.XX`)
  - En `closedTradesColumns`: actualizar la celda de `REASON` para renderizar `SL (SMA200)` cuando `item.exit_reason === 'SL' && item.strategy_props?.exit_trigger === 'sma200_break'`, y el valor literal de `item.exit_reason` (o `-`) en el resto de los casos.
  - En `getTop5Columns` y `getLivePositionsColumns`: seleccionar las columnas base mediante un `switch (strategy)` (`'turtle'`, `'garp'`, default `'kotegawa'`). En `getLivePositionsColumns`, `canPyramid` sigue restringido a `strategy === 'turtle'`.
- **Alternativa considerada:** Mostrar `P/E`, `ROE` y `RSI` en columnas separadas en `Today's top 5`. Se descartó porque 6–7 columnas + `ACTION` generarían scroll horizontal constante en Column 1 (1/3 del viewport).

### 2. Selector de 3 estrategias sin overflow en `Header.tsx`
- **Decisión:** Agregar el botón `GARP` al `role="group"` de `Header.tsx`, usar un mapa de subtítulos por estrategia (`kotegawa` -> `'Mean Reversion (Kotegawa)'`, `turtle` -> `'Trend Following (Turtle)'`, `garp` -> `'GARP + Pullback'`), y permitir `flex-wrap` (con `gap-0.5` y padding compacto `px-1.5 py-0.5`) en el contenedor de botones para que en `md` (`768px–1023px`) nunca desborde el ancho de Card 1.
- **Alternativa considerada:** Reemplazar los botones por un `<select>` dropdown en mobile/tablet. Se descartó para mantener consistencia visual y cambio de estrategia en un solo clic en todos los breakpoints.

### 3. Ocultar `Target` e inicializar `strategy_props` GARP en `TradeEntryForm.tsx`
- **Decisión:**
  - Cuando `strategy === 'garp'`: no renderizar el bloque del input `Target` (la fila de Stop Loss pasa a ocupar el ancho disponible o mantiene su layout limpio sin hueco vacío), omitir la validación de `target`, y enviar siempre `target: null` en el `INSERT` a `public.trades`.
  - En `buildStrategyProps()`: añadir rama para `strategy === 'garp'` que retorna:
    ```ts
    {
      ...baseNotes,
      initial_stop: stopRounded,
      active_stop: stopRounded,
      highest_high: entryRounded,
      trailing_activated: false,
      trailing_activation_price: Number((entryRounded * 1.15).toFixed(2)),
      trailing_activation_pct: 15.0,
      trailing_distance_pct: 10.0,
      consecutive_below_sma200: 0,
      ...(candProps?.sma_200 != null ? { sma_200_at_entry: Number(candProps.sma_200) } : {}),
      ...(candProps?.pe_ratio != null ? { pe_ratio: Number(candProps.pe_ratio) } : {}),
      ...(candProps?.pe_source != null ? { pe_source: String(candProps.pe_source) } : {}),
      ...(candProps?.roe_pct != null ? { roe_pct: Number(candProps.roe_pct) } : {}),
      ...(candProps?.debt_to_equity != null ? { debt_to_equity: Number(candProps.debt_to_equity) } : {}),
      ...(candProps?.revenue_growth_pct != null ? { revenue_growth_pct: Number(candProps.revenue_growth_pct) } : {}),
    }
    ```
  - Solo copiar `candProps` cuando `selectedCandidate` corresponde al ticker actual (`selectedCandidate?.ticker?.toUpperCase() === cleanTicker`), evitando arrastrar fundamentales de otro ticker si el usuario sobrescribió manualmente el campo.
- **Alternativa considerada:** Mostrar el input `Target` deshabilitado con placeholder `N/A`. Se descartó por decisión explícita para mantener el formulario más limpio y evitar confusión con `turtle`.

### 4. `CloseTradeModal.tsx` y `Dashboard.tsx`
- **Decisión:**
  - En `CloseTradeModal.tsx`: inicializar `exitReason` en `'TRAILING_STOP'` cuando `trade.strategy === 'turtle' || trade.strategy === 'garp'` (y `'TP'` para `'kotegawa'`). Calcular dinámicamente la etiqueta de la opción `TRAILING_STOP`:
    - `'garp'` -> `TRAILING_STOP — Trailing Stop (-10%)`
    - `'turtle'` -> `TRAILING_STOP — Trailing Stop (20d / 2N)`
    - default (`'kotegawa'`) -> `TRAILING_STOP — Trailing Stop`
  - En `Dashboard.tsx`: cambiar `rrr` a `activeStrategy === 'kotegawa' ? '1 : 0.85' : '-'`.
- **Alternativa considerada:** Dejar la etiqueta fija `(20d / 2N)` o crear un nuevo `exit_reason`. Se descartó porque `(20d / 2N)` es incorrecto para GARP y la taxonomía de `exit_reason` debe mantenerse limpia (Decision #4 de Fase A).

## Risks / Trade-offs

- **[Ancho ajustado en `Header.tsx` a `768px` (`md:`)]** → Mitigación: usar `flex-wrap` y `min-w-0` en el grupo de botones y verificar visualmente en `375px`, `768px` y `1366px`.
- **[Datos GARP aún vacíos en Supabase hasta la primera corrida del pipeline]** → Mitigación: todas las tablas y KPIs ya toleran arrays vacíos y valores `null`/`undefined` con fallback `-`.
- **[Mismatch de fundamentales si el operador cambia el ticker manualmente tras un Quick-Add]** → Mitigación: condicionar la copia de `selectedCandidate.strategy_props` a que `selectedCandidate.ticker` coincida con el ticker enviado.
