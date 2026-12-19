# Design — Fixed Income Radar Expansion (Spec 5.2)

## Context

El módulo de Renta Fija (`backend/fixed_income/` + `frontend/src/components/FixedIncome/`) ya cuenta con:
- Esquema PostgreSQL/Supabase completo en `schema.sql` (`on_catalog`, `on_snapshots`, `on_positions` con RLS).
- Motor de valuación BYMA T+1 en `on_math.py` (`calculate_bond_metrics`, `calculate_xirr`).
- Pipeline diario idempotente en `on_loader.py` que sincroniza `catalog_seed.json` y hace upsert diario desde `data912.com/live/arg_corp`.
- Cockpit widescreen en `FixedIncomeDashboard.tsx` + `OnRadarTable.tsx` con caché diario en `localStorage` (`dailyCache.ts`).

Ver `proposal.md` para la motivación y `specs/*/spec.md` para los requisitos de comportamiento.

## Goals / Non-Goals

**Goals:**
- Escalar `catalog_seed.json` de 20 a **84 ONs verificadas** (las 20 actuales + las 64 especies nuevas del Top 80 por volumen real en Data912) sin errores de VR, fechas ni tickers cruzados.
- Proveer auditoría automatizada (estática + dinámica contra Data912/`on_math.py`) que bloquee errores estructurales y destaque anomalías de mercado antes de sembrar.
- Detectar pasivamente en la corrida diaria nuevas especies `D` líquidas fuera de catálogo sin llamadas HTTP adicionales.
- Incorporar filtrado avanzado 100% client-side en `OnRadarTable.tsx` con presets de 1 click, contador y `TIR Prom. Radar` reactivo en el Header.
- Mantener cero migraciones SQL y bajo consumo de red/almacenamiento (`< 150 KB` en `localStorage`).

**Non-Goals:**
- No se agregan columnas nuevas a `on_catalog` ni `on_snapshots` (no hay migración SQL).
- No se agrega filtro por `min_denomination` (lámina mínima) en esta iteración.
- No se incorpora virtualización de filas ni paginación en `OnRadarTable` (~84 filas renderizan en `< 5 ms` en React).
- No se integra ninguna API paga de prospectos/flujos en runtime; la fuente de verdad sigue siendo `catalog_seed.json` versionado en Git.

## Decisions

### 1. Universo objetivo: Top 80 por volumen + 20 existentes (84 ONs totales)
- **Decisión:** Mantener las 20 especies actuales de `catalog_seed.json` (todas operan activamente y protegen integridad referencial con `on_positions`) y sumar los 64 tickers nuevos del Top 80 por volumen en `data912.com/live/arg_corp`.
- **Alternativa considerada:** Score combinado volumen + `q_op` (sumando especies retail de menor volumen). Descartado por decisión del operador para priorizar liquidez nominal y acotar el mantenimiento inicial a ~84 especies.

### 2. Carga incremental verificada por lotes + auditoría estática/dinámica
- **Decisión:** Poblar `catalog_seed.json` en 3–4 lotes ordenados por emisor/grupo (15–20 ONs por lote) usando fuentes verificables (Puente Research Excel, IAMC, Bonistas, CNV), y ejecutar un validador dedicado (`backend/fixed_income/audit_catalog.py`, integrado también con `on_loader.py --audit`) después de cada lote.
- **Checks estáticos (offline):**
  - Unicidad de `ticker_d` y `ticker_o`; sufijos `D` / `O`; `law in ('NY', 'ARG')`; `coupon_rate > 0`.
  - `issue_date < maturity_date`; fechas de `cashflows` estrictamente crecientes; última fecha `== maturity_date`.
  - `VR_actual > 0`; `sum(amortization) <= 100.05`.
  - Cupones intermedios consistentes con `VR_previo * (coupon_rate / freq) / 100` (con tolerancia para primer/último cupón irregular y redondeos de prospecto).
- **Checks dinámicos (contra Data912 + `on_math.py`):**
  - Alertas no bloqueantes (revisión manual) si `parity` fuera de `[70%, 125%]`, `tir` fuera de `[1%, 20%]`, o `price_usd is None`.
  - Error bloqueante en modo `--strict` si hay fallos estructurales estáticos o `VR <= 0`.
- **Alternativa considerada:** Scrapear un sitio tercero en tiempo real. Descartado por fragilidad ante cambios de HTML, posibles bloqueos anti-bot y falta de auditabilidad en Git.

### 3. Detector pasivo en `on_loader.py`
- **Decisión:** Agregar una función pura `find_uncataloged_liquid_ons(quotes_by_symbol, catalog_tickers, min_volume=100_000, min_ops=50, limit=10)` invocada al final de `run_pipeline()`. Reutiliza `quotes_by_symbol` ya descargado (0 requests extra) y emite un único `logger.warning(...)` con el Top 10 ordenado por volumen.

### 4. Derivación de esquema `Bullet` vs `Amortizable` en Frontend
- **Decisión:** Derivar `amortization_type: 'BULLET' | 'AMORTIZING'` al construir `OnRadarRow` en `FixedIncomeDashboard.tsx` (`cashflows.filter(cf => Number(cf.amortization) > 0).length <= 1 ? 'BULLET' : 'AMORTIZING'`). Evita duplicar información en BD y reutiliza la misma lógica que ya muestra la ficha técnica.

### 5. Barra de filtros en 2 niveles + Header KPI reactivo
- **Decisión de UI:**
  - **Nivel 1 (fijo):** Pills de Ley (`Todas` / `NY` / `ARG`), buscador de texto, botón toggle `Filtros (N)` con badge de filtros avanzados activos, botón `Limpiar` (condicional) y contador `Mostrando X de Y ONs`.
  - **Nivel 2A (fijo, compacto, scroll horizontal en mobile):** Presets de 1 click (`Zona Objetivo: TIR >= 6.5% · NY`, `Bajo la par: Paridad < 100%`, `Cortas: Vto <= 2028`, `Alta Liquidez: Vol >= 100k`). Cada preset escribe directamente en el estado de filtros (y volver a clickearlo los limpia) para que el usuario siempre vea y pueda refinar los criterios activos.
  - **Nivel 2B (colapsable):** Grid compacto con inputs numéricos (`TIR mín %`, `Paridad máx %`, `Vto hasta` año, `Mod. Dur máx`, `Vol mín`, `Ops mín`) y selectores categóricos (`Sector` dinámico según `rows`, `Esquema: Todas | Bullet | Amortizable`).
- **Header KPI reactivo (`TIR Prom. Radar`):**
  - `OnRadarTable` notifica al padre (`FixedIncomeDashboard`) mediante un callback `onFilteredRowsChange(filteredRows, hasActiveFilters)` (o bien el estado de filtros se mantiene en `OnRadarTable` y reporta el resumen `{ avgTir, filteredCount, totalCount, isFiltered }` via `useEffect`). Reportar solo el resumen primitivo evita re-renders innecesarios y mantiene toda la lógica de filtros encapsulada en `OnRadarTable`.
  - Cálculo saneado de `avgTir`: promediar únicamente filas con `tir != null && Number.isFinite(tir) && tir > 0 && tir <= 40` para que bonos próximos a vencer con distorsiones de liquidez (ej. `PNDCD` en `-23.44%`) no corrompan el KPI.
  - `FixedIncomeHeaderStats` agrega `isFiltered?: boolean`, `filteredCount?: number`, `totalCount?: number` para que `Header.tsx` muestre subtexto `"Selección filtrada (X de Y ONs)"` cuando hay filtros activos o `"Rendimiento anual USD"` cuando se ve el universo completo.

### 6. Invalidación de caché diaria (`fi_market_v2`) y scroll mobile
- **Decisión:** Cambiar `FI_MARKET_CACHE_KEY` en `FixedIncomeDashboard.tsx` de `'fi_market'` a `'fi_market_v2'`. Garantiza que usuarios con la caché del mismo día (20 ONs) descarguen inmediatamente el catálogo ampliado (84 ONs) tras el deploy.
- **Scroll mobile:** Agregar `max-h-[70vh] md:max-h-none` al contenedor scrollable de `OnRadarTable.tsx` para acotar la altura en pantallas `< md` manteniendo el sticky header y el acceso fluido al Tracker y Calendario.

## Risks / Trade-offs

- **[Error manual en flujos al cargar ~64 ONs] →** Mitigado con carga en lotes pequeños por emisor + `audit_catalog.py --strict` que cruza automáticamente contra Data912 (`parity 70%–125%`, `tir 1%–20%`, consistencia de cupones y fechas) antes de aceptar cada lote.
- **[Bonos amortizados en el Top 80 con VR < 100] →** Si se carga VR=100 por error en una ON ya amortizada (ej. `MR46D` cotizando a 75.50), `parity` y `tir` saltarán inmediatamente en el audit dinámico. Siempre verificar amortizaciones pasadas y VR actual en Puente/IAMC.
- **[Re-renders del Header al tipear en filtros] →** Mitigado reportando desde `OnRadarTable` un resumen primitivo (`avgTir`, `filteredCount`, `isFiltered`) comparado por valor antes de llamar a `setFixedIncomeStats`.
- **[Peso en `localStorage` a futuro si supera 200+ ONs] →** Con 84 ONs el payload es ~120 KB (<2.5% de la cuota de 5 MB); recién arriba de 1.000 ONs habría que revisar paginación o compresión.

## Migration Plan

1. Implementar `audit_catalog.py` + detector pasivo en `on_loader.py` + tests unitarios.
2. Cargar los 64 tickers nuevos en `catalog_seed.json` en 3–4 lotes verificados, ejecutando `python -m fixed_income.on_loader --audit` tras cada lote hasta tener 0 errores estructurales y todas las alertas explicadas/resueltas.
3. Ejecutar `python -m fixed_income.on_loader` contra Supabase para sincronizar las 84 especies en `on_catalog` y generar el snapshot diario en `on_snapshots`.
4. Implementar los filtros avanzados, el KPI reactivo del Header, `fi_market_v2` y el ajuste mobile en `frontend/src/`.
5. Verificar build de TypeScript/Vite (`npm run build`) y pruebas de backend (`pytest`).
6. **Rollback:** Si algún ticker nuevo tuviera un error detectado en producción, se puede marcar `is_active: false` o corregir su entrada en `catalog_seed.json` y re-ejecutar `on_loader.py` (upsert idempotente sin pérdida de datos ni migraciones destructivas).
