# Proposal

## Why

El módulo de Renta Fija actualmente cubre solo 20 Obligaciones Negociables (ONs) y ofrece únicamente filtrado por Ley (`Todas` / `NY` / `ARG`) y búsqueda de texto. En el mercado real (`data912.com/live/arg_corp`) operan más de 250 especies `D` activas y el Top 80 por volumen concentra decenas de emisores líquidos que hoy quedan fuera del Radar; escalar el catálogo a ~84 ONs verificadas y dotar al Radar de filtros avanzados 100% client-side convierte la vista en un verdadero screener de renta fija sin sumar consultas a Supabase.

## What Changes

- **Expansión verificada del catálogo (`backend/fixed_income/catalog_seed.json`):** Escalar de 20 a **84 ONs líquidas** (las 20 actuales + los 64 tickers nuevos del Top 80 por volumen real en `data912.com/live/arg_corp`), cargadas incrementalmente por lotes desde fuentes verificables (Puente Excel, IAMC, Bonistas, CNV) sin inventar flujos de memoria.
- **Auditoría estricta de catálogo (`backend/fixed_income/`):** Incorporar validaciones estáticas (unicidad de tickers, consistencia de fechas, `maturity_date`, amortizaciones y cupones regulares) y dinámicas contra precios reales de Data912 + `on_math.py` (alertas si `parity` fuera de `70%–125%`, `tir` fuera de `1%–20%`, `VR <= 0` o sin precio) antes de ejecutar el seed.
- **Detector pasivo de liquidez fuera de catálogo (`backend/fixed_income/on_loader.py`):** Al final de cada corrida diaria (sin llamadas HTTP adicionales), loguear un resumen con el Top 10 de especies `D` líquidas en Data912 que no estén en `on_catalog`.
- **Filtros avanzados y presets en el Radar (`frontend/src/components/FixedIncome/OnRadarTable.tsx`):** Implementar barra compacta en 2 niveles 100% client-side con filtros numéricos (`TIR mín`, `Paridad máx`, `Vto hasta`, `Mod. Duration máx`, `Volumen mín`, `Ops mín`), categóricos (`Ley`, `Sector`, `Amortización: Bullet / Amortizable`, búsqueda de texto), presets de 1 click (`Zona Objetivo`, `Bajo la par`, `Cortas <= 2028`, `Alta Liquidez`), contador `Mostrando X de Y ONs`, badge de filtros activos y botón `Limpiar`.
- **KPI `TIR Prom. Radar` reactivo al filtro (`FixedIncomeDashboard.tsx` + `Header.tsx`):** Hacer que la tarjeta `TIR Prom. Radar` del header refleje el promedio de la selección filtrada actual (excluyendo outliers extremos como TIR `<= 0` o `> 40%`) con subtexto dinámico según si hay filtros activos.
- **Caché versionada y scroll mobile:** Versionar la clave de caché diaria (`fi_market_v2`) para invalidar limpiamente la caché previa de 20 ONs al desplegar, y acotar la altura scrollable de la tabla en mobile (`max-h-[70vh] md:max-h-none`).

## Capabilities

### New Capabilities
- *(Ninguna — todos los cambios extienden capacidades existentes del módulo de Renta Fija.)*

### Modified Capabilities
- `fixed-income-pipeline`: Escala el catálogo curado de 15–25 a ~80–85 ONs líquidas, incorpora auditoría estática/dinámica pre-seed sobre `on_math.py` y agrega detección pasiva en logs de especies `D` líquidas fuera de catálogo.
- `fixed-income-dashboard`: Agrega filtrado avanzado client-side (numérico, categórico, presets de 1 click, contador y limpieza), hace reactivo el KPI `TIR Prom. Radar` del header a la selección filtrada, versiona la caché diaria (`fi_market_v2`) y ajusta el scroll mobile de la tabla.

## Impact

- **Backend (`backend/fixed_income/`):** `catalog_seed.json`, `on_loader.py`, nuevo script/módulo de auditoría (`audit_catalog.py` o extensión de `--audit`), y tests unitarios (`test_on_loader.py` / `test_audit_catalog.py`).
- **Base de datos (`backend/fixed_income/schema.sql`):** Sin cambios de esquema ni migraciones SQL requeridas (`on_catalog` y `on_snapshots` ya poseen todas las columnas necesarias).
- **Frontend (`frontend/src/`):** `components/FixedIncome/types.ts`, `components/FixedIncome/FixedIncomeDashboard.tsx`, `components/FixedIncome/OnRadarTable.tsx`, `components/Header.tsx`.
- **Almacenamiento / API:** ~84 filas en `on_catalog` y ~84 filas por fecha en `on_snapshots` (<10% del límite default de 1.000 filas de PostgREST; ~120 KB en `localStorage`). Sin llamadas extra a Data912 ni a Supabase.
