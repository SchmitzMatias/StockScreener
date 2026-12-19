# Tasks

## 1. Backend — Auditoría estricta y detector pasivo de liquidez

- [x] 1.1 Crear `backend/fixed_income/audit_catalog.py` con validaciones estáticas (unicidad de `ticker_d`/`ticker_o`, ley `NY`/`ARG`, `issue_date < maturity_date`, fechas de `cashflows` crecientes, última fecha igual a `maturity_date`, `VR > 0`, `sum(amortization) <= 100.05` y consistencia de cupones regulares) y validaciones dinámicas contra Data912 + `on_math.py` (`parity` en `70%–125%`, `tir` en `1%–20%`, `VR > 0`, cotización vigente), soportando flag `--strict` con exit code no-cero ante errores estructurales; verificar ejecutando `python -m fixed_income.audit_catalog --strict` sobre el catálogo actual.
- [x] 1.2 Integrar la auditoría mejorada en `backend/fixed_income/on_loader.py` (`--audit` y `--strict`) y agregar el detector pasivo `find_uncataloged_liquid_ons` al final de `run_pipeline()` (umbral `v >= 100_000` o `q_op >= 50`, Top 10 ordenado por volumen, `logger.warning` sin llamadas HTTP extra); verificar con `python -m fixed_income.on_loader --audit`.
- [x] 1.3 Agregar tests unitarios en `backend/fixed_income/test_on_loader.py` (y/o `test_audit_catalog.py`) cubriendo checks estáticos fallidos (duplicados, fecha fuera de orden, `VR <= 0`, cupón inconsistente), flags dinámicos (`[!PARIDAD]`, `[!TIR]`, `[!SIN_COTIZACION]`) y el detector pasivo de especies `D` fuera de catálogo; verificar ejecutando `pytest backend/fixed_income/`.

## 2. Backend — Expansión verificada del catálogo (`catalog_seed.json`, 20 → 84 ONs)

- [x] 2.1 Cargar Lote 1 (~20 especies nuevas del Top 80 por volumen: emisores de Oil & Gas y Energía — YPF, Vista, Pampa, PAE, Pluspetrol, TGS, etc.) en `backend/fixed_income/catalog_seed.json` con flujos verificados desde fuentes oficiales (Puente Excel / IAMC / Bonistas / CNV), y verificar con `python -m fixed_income.audit_catalog --strict` que no haya errores estructurales ni alertas sin justificar.
- [x] 2.2 Cargar Lote 2 (~22 especies nuevas del Top 80 por volumen: Telecom, IRSA, Cresud, Loma Negra, Genneia, Central Puerto, MSU, etc.) en `backend/fixed_income/catalog_seed.json` con flujos verificados, y verificar con `python -m fixed_income.audit_catalog --strict`.
- [x] 2.3 Cargar Lote 3 (restantes ~22 especies del Top 80 por volumen hasta completar las 84 ONs activas) en `backend/fixed_income/catalog_seed.json` con flujos verificados, y verificar con `python -m fixed_income.audit_catalog --strict` que las 84 especies pasen validación estática y muestren paridades y TIRs consistentes con el mercado real.
- [x] 2.4 Ejecutar `python -m fixed_income.on_loader` contra Supabase para sincronizar las 84 ONs en `public.on_catalog` y poblar el snapshot diario en `public.on_snapshots`, verificando en el log que se hayan upsertado 84 registros sin errores y que el detector pasivo funcione correctamente.

## 3. Frontend — Tipos, caché versionada y KPI reactivo en Header

- [x] 3.1 Actualizar `frontend/src/components/FixedIncome/types.ts` agregando `amortization_type: 'BULLET' | 'AMORTIZING'` en `OnRadarRow` y campos opcionales `isFiltered?: boolean`, `filteredCount?: number`, `totalCount?: number` en `FixedIncomeHeaderStats`; verificar compilación de tipos con `npm run build` en `frontend/`.
- [x] 3.2 Actualizar `frontend/src/components/FixedIncome/FixedIncomeDashboard.tsx` para derivar `amortization_type` en `radarRows`, versionar la clave de caché diaria a `fi_market_v2`, y recibir el resumen filtrado desde `OnRadarTable` para calcular el `avgTir` reactivo en el Header (excluyendo outliers `tir <= 0` o `tir > 40%`); actualizar `frontend/src/components/Header.tsx` para mostrar subtexto dinámico (`"Selección filtrada (X de Y ONs)"` vs `"Rendimiento anual USD"`). Verificar que `npm run build` compile sin errores.

## 4. Frontend — Filtros avanzados, presets y scroll mobile en `OnRadarTable.tsx`

- [x] 4.1 Implementar la barra de filtros compacta en 2 niveles en `frontend/src/components/FixedIncome/OnRadarTable.tsx`: Nivel 1 (Ley `Todas`/`NY`/`ARG`, buscador, botón toggle `Filtros (N)` con badge, botón `Limpiar`, contador `Mostrando X de Y ONs`), Nivel 2A (presets de 1 click toggleables: `Zona Objetivo`, `Bajo la par`, `Cortas <= 2028`, `Alta Liquidez`) y Nivel 2B colapsable (`TIR mín %`, `Paridad máx %`, `Vto hasta` año, `Mod. Dur máx`, `Vol mín`, `Ops mín`, `Sector` dinámico, `Esquema: Todas | Bullet | Amortizable`), todo 100% client-side en memoria. Verificar visualmente que todos los filtros y presets actualicen tabla, contador y `TIR Prom. Radar` instantáneamente sin llamadas a Supabase.
- [x] 4.2 Ajustar el contenedor scrollable de `OnRadarTable.tsx` con `max-h-[70vh] md:max-h-none` para acotar el alto en mobile manteniendo el `thead` sticky y la visibilidad del Tracker y Calendario debajo; verificar en viewport desktop y mobile y ejecutar `npm run build` en `frontend/`.

## 5. Verificación integral

- [x] 5.1 Ejecutar la suite completa de backend (`pytest backend/fixed_income/` + `python -m fixed_income.on_loader --audit --strict`) y el build de producción del frontend (`npm run build` en `frontend/`), confirmando 0 fallos, ~84 ONs cargadas, caché `fi_market_v2` liviana (<150 KB) y filtros/KPI funcionando de extremo a extremo.
