# Proposal

## Why

El ecosistema multi-estrategia actual (`backend/data_loader.py`) cubre reversión a la media de corto plazo (`kotegawa`) y seguimiento de tendencia por ruptura (`turtle`), pero carece de una estrategia híbrida fundamental + técnica de mediano plazo (semanas/meses). Incorporar el motor **GARP + Pullback (`garp`)** en el pipeline diario permite detectar empresas de calidad y crecimiento a valuación razonable en retrocesos sobre su tendencia alcista, y evaluar automáticamente su *edge* en Supabase sin añadir tablas ni columnas fuera de `strategy_props`.

## What Changes

- **Nuevo motor híbrido GARP + Pullback (`backend/garp_engine.py`):**
  - **Etapa 1 (Filtro técnico vectorizado sobre el batch `250d` del S&P 500):** Tendencia macro (`Close > SMA_200` y `SMA_50 > SMA_200`), pullback (`Low <= SMA_50 * 1.02` y `RSI_14 <= 48`), y confirmación de vela verde (`Close > Open`).
  - **Etapa 2 (Filtro fundamental estricto con `yfinance` solo sobre sobrevivientes técnicos):** Normalización explícita de unidades (`debtToEquity / 100`, `returnOnEquity * 100`, `revenueGrowth * 100`), política estricta ante `None` (descarte si falta cualquiera de las 4 métricas), P/E con `trailingPE` y fallback a `forwardPE` únicamente cuando `trailingPE` es `None` (registrando `pe_source`), y umbrales `0 < P/E <= 30`, `ROE >= 15%`, `0 <= Debt/Equity <= 1.5`, `Revenue Growth YoY >= 8%`.
  - **Ranking Top 5 (Score Compuesto 0–100):** Ponderación 30% Valuación (P/E), 25% Calidad (ROE), 25% Crecimiento (Revenue Growth YoY) y 20% Timing técnico (RSI), emitiendo candidatos bajo el contrato unificado con `target = null`, `stop_loss = round(close * 0.88, 2)` y métricas normalizadas en `strategy_props`.
- **Extensión multi-estrategia en `backend/data_loader.py`:**
  - Registro de `'garp'` en `ENABLED_STRATEGIES = ["kotegawa", "turtle", "garp"]` y ejecución en el loop principal reutilizando la descarga compartida `250d`.
  - Parámetro opcional `include_calendar: bool = True` en `get_ticker_fundamentals` para que GARP consulte solo `.info` sin overhead de calendario de earnings.
  - **`evaluate_open_trades` para `garp`:** Ampliación de ventana histórica a `period="1y"` para trades abiertos de `garp`; evaluación diaria conservadora (anti *look-ahead*): (1) stop intradía `Low <= active_stop` (`exit_reason = "TRAILING_STOP"` si `trailing_activated`, o `"SL"` si está en el `-12%` inicial); (2) salida estructural al cierre por 2 cierres consecutivos por debajo de `SMA_200` (`exit_reason = "SL"` con `strategy_props.exit_trigger = "sma200_break"` y `exit_price = close_today`); (3) si sigue abierto, actualización *ratchet* de `highest_high`, activación de trailing en `+15%` (`highest_high * 0.90`), `active_stop`, `consecutive_below_sma200` y sincronización de `stop_loss`.
  - **`append_new_trades` para `garp`:** Reutilización del límite independiente de **Portfolio Heat** (`MAX_OPEN_POSITIONS_PER_STRATEGY = 5`) e inicialización del contrato `strategy_props` para trades de `garp`.
- **Cobertura de tests unitarios (`backend/test_multi_strategy.py`):** Pruebas para filtros técnicos/fundamentales, normalización de unidades, política estricta de `None`, fallback de P/E, score compuesto 0–100, ciclo de vida completo en `evaluate_open_trades` (SL `-12%`, trailing stop con activación `+15%`, 2 cierres `< SMA_200` con `exit_reason = "SL"` y `exit_trigger = "sma200_break"`, historia insuficiente) y Portfolio Heat independiente para `garp`.
- **Prerrequisito manual en Supabase (pre-deploy):** Actualizar los dos `CHECK` constraints existentes (`check_candidates_target_by_strategy` en `public.screener_candidates` y `check_target_by_strategy` en `public.trades`) mediante `ALTER TABLE` manual para admitir `strategy = 'garp'` con `target IS NULL`.
- **Fuera de alcance (Fase B):** Todo cambio en el Frontend React (`frontend/`) queda explícitamente excluido de esta propuesta.

## Capabilities

### New Capabilities
- `garp-strategy-engine`: Motor cuantitativo híbrido GARP + Pullback sobre el S&P 500 (filtro técnico vectorizado + filtro fundamental estricto con normalización de unidades de `yfinance` + score compuesto 0–100 y payload normalizado en `strategy_props`).

### Modified Capabilities
- `persistence-pipeline`: Extensión del pipeline diario para incluir `'garp'` en el loop multi-estrategia, descargar ventana `1y` en `evaluate_open_trades` para evaluar stops, trailing con activación y salida estructural por SMA 200 (con taxonomía limpia de `exit_reason`), e inicializar el estado GARP en `append_new_trades` respetando el cupo independiente de 5 posiciones abiertas.

## Impact

- **Archivos nuevos:** `backend/garp_engine.py`.
- **Archivos modificados:** `backend/data_loader.py`, `backend/technical_analysis.py` (guardia de división por cero en `calculate_rsi`), `backend/test_multi_strategy.py`.
- **Base de datos (Supabase):** Sin nuevas tablas ni columnas (respeta Invariante Anti-Sparse). Requiere `ALTER TABLE` manual previo al deploy sobre `check_candidates_target_by_strategy` y `check_target_by_strategy` para habilitar `'garp'` con `target IS NULL`.
- **Orquestación:** `.github/workflows/daily_run.yml` continúa ejecutando `python data_loader.py` sin modificaciones.
