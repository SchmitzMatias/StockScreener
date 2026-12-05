# Tasks

## 1. Tipos y Definiciones de Tablas (`frontend/src/components/Dashboard/DashboardTables.tsx`)

- [x] 1.1 Ampliar `StrategyType` a `'kotegawa' | 'turtle' | 'garp'` y tipar las propiedades opcionales de GARP (`sma_50`, `sma_200`, `rsi_14`, `pe_ratio`, `pe_source`, `roe_pct`, `debt_to_equity`, `revenue_growth_pct`, `initial_stop_pct`, `trailing_activation_pct`, `trailing_distance_pct`) en `Top5Candidate.strategy_props`, verificando compilación sin errores de tipos con `npx tsc --noEmit` en `frontend/`.
- [x] 1.2 Definir `garpTop5Columns` (`Ticker | Close | Score | P/E · ROE | Stop (-12%)` con fallbacks `-`), `garpLivePositionsColumns` (`Ticker | ENTRY DATE | ACTUAL ENTRY | TRAIL TRIGGER | STOP LOSS`, mostrando `trailing_activation_price` mientras `trailing_activated` es `false` y badge `Active` + `highest_high` cuando es `true`), y actualizar `getTop5Columns` y `getLivePositionsColumns` para enrutar `'garp'` manteniendo `[+ Unidad]` restringido a `'turtle'`; verificar con `npx tsc --noEmit`.
- [x] 1.3 Actualizar `closedTradesColumns` para renderizar `SL (SMA200)` en la columna `REASON` cuando `exit_reason === 'SL'` y `strategy_props?.exit_trigger === 'sma200_break'`, manteniendo el valor literal de `exit_reason` en el resto de los casos; verificar con `npx tsc --noEmit`.

## 2. Selector Global y Dashboard (`Header.tsx`, `Dashboard.tsx`)

- [x] 2.1 Agregar el tercer botón `GARP` al selector segmentado de `frontend/src/components/Header.tsx` (`[ Kotegawa | Turtle | GARP ]`) con `flex-wrap` / padding compacto para evitar overflow horizontal en `md:` (`768px–1023px`) y agregar el subtítulo `'GARP + Pullback'` para `'garp'`; verificar con `npx tsc --noEmit`.
- [x] 2.2 Actualizar `rrr` en `frontend/src/components/Dashboard/Dashboard.tsx` para mostrar `'-'` cuando `activeStrategy` es `'garp'` (solo `'1 : 0.85'` para `'kotegawa'`); verificar que cambiar entre `Kotegawa`, `Turtle` y `GARP` limpia selecciones transitorias y filtra `screener_candidates` y `trades` por `activeStrategy`.

## 3. Trading Journal y Modal de Cierre (`TradeEntryForm.tsx`, `CloseTradeModal.tsx`)

- [x] 3.1 Actualizar `frontend/src/components/Dashboard/TradeEntryForm.tsx` para ocultar el campo `Target` cuando `strategy === 'garp'`, omitir su validación y enviar siempre `target: null`, e implementar la rama GARP en `buildStrategyProps()` (`initial_stop`, `active_stop`, `highest_high`, `trailing_activated: false`, `trailing_activation_price`, `trailing_activation_pct: 15.0`, `trailing_distance_pct: 10.0`, `consecutive_below_sma200: 0`, copiando `sma_200_at_entry`, `pe_ratio`, `pe_source`, `roe_pct`, `debt_to_equity`, `revenue_growth_pct` cuando `selectedCandidate` coincide con el ticker); verificar con `npx tsc --noEmit`.
- [x] 3.2 Actualizar `frontend/src/components/Dashboard/CloseTradeModal.tsx` para preseleccionar `'TRAILING_STOP'` cuando `trade.strategy === 'garp'` (igual que `'turtle'`) y hacer la etiqueta de `TRAILING_STOP` sensible a la estrategia (`Trailing Stop (-10%)` para `'garp'`, `Trailing Stop (20d / 2N)` para `'turtle'`, `Trailing Stop` por defecto); verificar con `npx tsc --noEmit`.

## 4. Verificación de Integración y Build

- [x] 4.1 Ejecutar `npm run build` en `frontend/` y confirmar que la compilación TypeScript + bundle Vite finalizan sin errores ni regresiones en `kotegawa` y `turtle`.
