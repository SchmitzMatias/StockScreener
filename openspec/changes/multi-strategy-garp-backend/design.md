# Design

## Context

El pipeline diario (`backend/data_loader.py`) ya implementa una arquitectura multi-estrategia secuencial sobre una única descarga batch (`period="250d"`) del S&P 500, ejecutando `evaluate_open_trades` antes del escaneo para liberar cupos de Portfolio Heat (`MAX_OPEN_POSITIONS_PER_STRATEGY = 5`) y persistiendo resultados en `public.screener_candidates` y `public.trades` bajo la Invariante Anti-Sparse (`strategy_props` JSONB). Ver [proposal.md](proposal.md) para la motivación y alcance.

Restricciones relevantes observadas en el sistema actual:
- `backend/technical_analysis.py` ya provee `calculate_rsi(series, periods=14)` con suavizado de Wilder (`ewm(alpha=1/14, adjust=False)`), equivalente al `ta.rsi(close, 14)` de Pine Script, pero requiere guardia cuando `avg_loss == 0`.
- `backend/data_loader.py` descarga `period="3mo"` para `turtle` y `period="1d"` para `kotegawa` en `evaluate_open_trades`, insuficiente para evaluar `SMA_200` en `garp`.
- `get_ticker_fundamentals(ticker)` actualmente siempre consulta `ticker.calendar` / `get_earnings_dates()`, lo cual añade una segunda request HTTP innecesaria para `garp`.
- En Supabase existen dos `CHECK` constraints (`check_candidates_target_by_strategy` y `check_target_by_strategy`) que restringen las combinaciones válidas de `(strategy, target)` a `'kotegawa'` (con `target IS NOT NULL`) y `'turtle'`, por lo que deben ampliarse manualmente antes del deploy para admitir `'garp'` con `target IS NULL`.

## Goals / Non-Goals

**Goals:**
- Implementar `backend/garp_engine.py` como módulo autónomo que consuma el DataFrame batch `250d` y retorne hasta el Top 5 bajo el contrato unificado de candidatos.
- Garantizar normalización explícita de unidades de `yfinance` antes de cualquier comparación de umbrales o persistencia en `strategy_props`.
- Evitar *look-ahead bias* en `evaluate_open_trades` al evaluar stops diarios y *trailing stop* sobre barras `1d`.
- Mantener limpia la taxonomía general de `exit_reason` (`"SL"`, `"TRAILING_STOP"`, `"TP"`, `"MANUAL"`) sin introducir nuevos valores específicos de estrategia.
- Aislar el riesgo y la ejecución de `garp` en tests unitarios determinísticos en `backend/test_multi_strategy.py` sin llamadas reales a red ni a Supabase.

**Non-Goals:**
- Cambios de interfaz, tipos o consultas en `frontend/` (Fase B).
- Paralelización multihilo de consultas `.info` a Yahoo Finance (se evita intencionalmente para prevenir rate-limits 429 y bloqueos SQLite de caché local de `yfinance`).
- Creación de archivos de migración SQL automatizados en el repo (el esquema en Supabase se gestiona manualmente vía SQL Editor).

## Decisions

### 1. Módulo autónomo `backend/garp_engine.py` en dos etapas (Técnica -> Fundamental)
- **Decisión:** Crear `run_garp_strategy(df_raw: pd.DataFrame) -> List[Dict[str, Any]]` replicando el patrón de `backend/turtle_engine.py` (`_stack_batch_dataframe`, validación explícita de columnas `{"Open", "High", "Low", "Close"}`, cálculo vectorizado en Pandas).
  - **Etapa 1 (Vectorizada sobre S&P 500):** Calcula `SMA_50`, `SMA_200` y `RSI_14` (reutilizando `calculate_rsi` de `technical_analysis.py` con guardia `avg_loss == 0 -> RSI = 100.0`). Filtra `Close > SMA_200`, `SMA_50 > SMA_200`, `Low <= SMA_50 * 1.02`, `RSI_14 <= 48` y `Close > Open`.
  - **Etapa 2 (Secuencial solo sobre sobrevivientes técnicos):** Llama a `get_ticker_fundamentals(ticker, include_calendar=False)` para obtener exclusivamente `ticker.info` sin consultar calendario de earnings.
- **Alternativa considerada:** Reutilizar `df_procesado` de `technical_analysis.py`. Se descartó porque `df_procesado` no calcula `SMA_50` y acoplaría innecesariamente GARP a los cambios de Kotegawa; mantener `garp_engine.py` autocontenido al igual que `turtle_engine.py` facilita pruebas y mantenimiento.

### 2. Normalización explícita de `yfinance`, fallback de P/E y política estricta de `None`
- **Decisión:** Antes de evaluar umbrales o guardar en `strategy_props`, convertir explícitamente las unidades de `yfinance`:
  - `pe_ratio`: usar `info.get("trailingPE")` si no es `None` (`pe_source = "trailing"`). Únicamente si `trailingPE is None`, usar `info.get("forwardPE")` (`pe_source = "forward"`). No hacer fallback si `trailingPE <= 0` o `> 30` (un P/E trailing negativo o excesivo descarta el ticker).
  - `roe_pct = float(returnOnEquity) * 100.0` (umbral `>= 15.0`).
  - `debt_to_equity = float(debtToEquity) / 100.0` (umbral `0.0 <= debt_to_equity <= 1.5`, excluyendo valores negativos por patrimonio neto negativo).
  - `revenue_growth_pct = float(revenueGrowth) * 100.0` (umbral `>= 8.0`).
  - Si cualquiera de las 4 métricas es `None`, no numérica o `NaN`/`Inf`, descartar el ticker y registrar en log `DEBUG`/`WARNING`.
- **Alternativa considerada:** Permitir `None` como en Kotegawa (`scoring_engine.py`). Se descartó porque en GARP la tesis central es calidad y crecimiento verificables; dejar pasar `None` introduciría bancos/REITs sin `debtToEquity` o empresas con datos rotos.

### 3. Fórmula de Score Compuesto 0–100 (Top 5)
- **Decisión:** Calcular el score sobre los valores ya normalizados y redondear a 2 decimales:
  - **Valuación (30%):** `max(0.0, (30.0 - pe_ratio) / 30.0) * 30.0`
  - **Calidad ROE (25%):** `min(roe_pct / 40.0, 1.0) * 25.0` (satura en 40% ROE)
  - **Crecimiento YoY (25%):** `min(revenue_growth_pct / 30.0, 1.0) * 25.0` (satura en 30% YoY)
  - **Timing Técnico RSI (20%):** `max(0.0, min(1.0, (48.0 - rsi_14) / 18.0)) * 20.0` (RSI `<= 30` -> 20 pts, RSI `48` -> 0 pts)
  - Ordenar descendente por `score` y seleccionar hasta `5` candidatos.
- **Alternativa considerada:** Ranking directo por PEG (`P/E / (RevGrowth * 100)`). Se eligió el score compuesto 0–100 por consistencia con el rango 0–100 de Kotegawa y porque pondera simultáneamente calidad (ROE) y profundidad del pullback (RSI).

### 4. Evaluación conservadora de posiciones abiertas (`evaluate_open_trades`) con ventana `1y`
- **Decisión:** Para trades abiertos con `strategy == "garp"`, descargar `ticker_obj.history(period="1y")` (~250 ruedas, garantizando `>= 201` sesiones para `SMA_200` de hoy y ayer) y ejecutar en orden estricto anti *look-ahead*:
  1. **Check intradía de stop (contra `active_stop` vigente al inicio de la rueda):**
     - Si `low_today <= active_stop`: cerrar posición con `exit_price = round(active_stop, 2)` y `exit_reason = "TRAILING_STOP"` si `trailing_activated` es `True`, o `"SL"` si es `False`.
  2. **Check estructural al cierre (`SMA_200`):**
     - Si la serie tiene `>= 201` cierres válidos y tanto `close_today < sma200_today` como `close_prev < sma200_prev`: cerrar con `exit_price = round(close_today, 2)`, `exit_reason = "SL"`, y registrar en `strategy_props`: `consecutive_below_sma200 = 2` y `exit_trigger = "sma200_break"`.
     - Si hay `< 201` velas válidas o `SMA_200` es `NaN`, loguear warning y omitir únicamente el check estructural.
  3. **Actualización *ratchet* (solo si la posición continúa `OPEN`):**
     - `highest_high = round(max(highest_high, high_today), 2)`
     - Si `highest_high >= round(entry_price * 1.15, 2)` (o `highest_high >= entry_price * 1.15`): `trailing_activated = True`, `candidate_stop = round(highest_high * 0.90, 2)`, `active_stop = round(max(active_stop, candidate_stop), 2)`.
     - Actualizar `consecutive_below_sma200 = 1` si `sma200_today` es válido y `close_today < sma200_today`, caso contrario `0`.
     - Persistir en Supabase `stop_loss = active_stop` y `strategy_props` únicamente si cambió algún campo de estado.
- **Alternativa considerada:** Actualizar `highest_high` antes de evaluar `low_today <= active_stop`, o crear `exit_reason = "SMA200_EXIT"`. Lo primero introduciría *look-ahead bias* en barras diarias (asumiendo que el máximo ocurrió antes del mínimo); lo segundo ensuciaría la taxonomía general de `exit_reason`.

### 5. Contrato `strategy_props` (JSONB) para `screener_candidates` y `trades`
- **En `screener_candidates`** (`strategy = "garp"`, `target = None`, `stop_loss = round(close_price * 0.88, 2)`):
  ```json
  {
    "sma_50": 182.40,
    "sma_200": 165.10,
    "rsi_14": 41.25,
    "pe_ratio": 22.40,
    "pe_source": "trailing",
    "roe_pct": 24.50,
    "debt_to_equity": 0.45,
    "revenue_growth_pct": 14.20,
    "initial_stop_pct": 12.0,
    "trailing_activation_pct": 15.0,
    "trailing_distance_pct": 10.0
  }
  ```
- **En `trades`** (`taken = False`, inicializado en `append_new_trades` con `target = None` y `stop_loss` copiado del candidato):
  ```json
  {
    "initial_stop": 160.51,
    "active_stop": 160.51,
    "highest_high": 182.40,
    "trailing_activated": false,
    "trailing_activation_price": 209.76,
    "trailing_activation_pct": 15.0,
    "trailing_distance_pct": 10.0,
    "consecutive_below_sma200": 0,
    "sma_200_at_entry": 165.10,
    "pe_ratio": 22.40,
    "pe_source": "trailing",
    "roe_pct": 24.50,
    "debt_to_equity": 0.45,
    "revenue_growth_pct": 14.20
  }
  ```
  (En cierre estructural por SMA 200 se añade `"exit_trigger": "sma200_break"`.)

## Risks / Trade-offs

- **[Rate-limit o respuestas incompletas de `yfinance.Ticker.info` en días con muchos sobrevivientes técnicos]** → Mitigación: Etapa 1 vectorizada reduce típicamente el universo a 5–30 tickers; se desactiva la consulta de calendario (`include_calendar=False`) reduciendo las requests a la mitad, y cualquier excepción por ticker se captura individualmente sin abortar el pipeline.
- **[Desincronización si el backend corre antes del `ALTER TABLE` manual en Supabase]** → Mitigación: Los `CHECK` constraints rechazarían inserts con `strategy = 'garp'`. El `ALTER TABLE` debe ejecutarse manualmente en Supabase antes de fusionar/desplegar la rama en `main`.
- **[Latencia adicional en `evaluate_open_trades` por ventana `1y`]** → Mitigación: Portfolio Heat limita a un máximo de 5 posiciones abiertas para `garp`, acotando el costo a <= 5 requests (~1–3 s totales).
- **[Empresas financieras/REITs excluidas por `debtToEquity = None`]** → Mitigación: Trade-off aceptado conscientemente bajo la política estricta para evitar falsos positivos de solvencia.

## Migration Plan

1. **Prerrequisito manual en Supabase (SQL Editor, pre-deploy):**
   Actualizar los constraints `check_candidates_target_by_strategy` (en `public.screener_candidates`) y `check_target_by_strategy` (en `public.trades`) para permitir `strategy = 'garp'` con `target IS NULL` (manteniendo intactas las reglas de `'kotegawa'` y `'turtle'`).
2. **Despliegue de código backend:**
   Incorporar `backend/garp_engine.py`, actualizar `backend/technical_analysis.py`, `backend/data_loader.py` y `backend/test_multi_strategy.py`.
3. **Verificación:**
   Ejecutar suite unitaria (`python -m unittest discover -s backend -p "test_*.py"`) y correr una ejecución controlada del pipeline o `workflow_dispatch` en GitHub Actions verificando inserciones con `strategy = 'garp'`.
4. **Rollback:**
   Remover `'garp'` de `ENABLED_STRATEGIES` en `backend/data_loader.py` si se detectara algún problema operativo; las estrategias `kotegawa` y `turtle` permanecen inalteradas.
