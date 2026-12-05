# Tasks

## 1. Utilidades Compartidas y Prerrequisitos de Indicadores

- [x] 1.1 Agregar guardia en `calculate_rsi` (`backend/technical_analysis.py`) para que `avg_loss == 0` con `avg_gain > 0` resuelva a `100.0` en lugar de `NaN`, y verificar con un test unitario en `backend/test_multi_strategy.py`.
- [x] 1.2 Agregar el parámetro opcional `include_calendar: bool = True` a `get_ticker_fundamentals` (`backend/data_loader.py`) para omitir consultas de calendario de earnings cuando es `False`, y verificar con un test unitario mockeado en `backend/test_multi_strategy.py` que solo se accede a `.info`.

## 2. Motor Híbrido GARP + Pullback (`backend/garp_engine.py`)

- [x] 2.1 Crear `backend/garp_engine.py` con la Etapa 1 vectorizada (`_stack_batch_dataframe`, validación de columnas `{"Open", "High", "Low", "Close"}`, cálculo de `SMA_50`, `SMA_200`, `RSI_14` y filtros `Close > SMA_200`, `SMA_50 > SMA_200`, `Low <= SMA_50 * 1.02`, `RSI_14 <= 48` y `Close > Open`), y verificar con tests unitarios en `backend/test_multi_strategy.py` cubriendo sobrevivientes válidos, historia `< 200` ruedas, falta de columna `Open` y vela roja.
- [x] 2.2 Implementar la Etapa 2 fundamental estricta en `backend/garp_engine.py` (`trailingPE` primario con fallback a `forwardPE` solo cuando `trailingPE is None` registrando `pe_source`, normalización explícita `debtToEquity / 100`, `returnOnEquity * 100`, `revenueGrowth * 100`, umbrales `0 < pe <= 30`, `roe_pct >= 15`, `0 <= debt_to_equity <= 1.5`, `revenue_growth_pct >= 8`, y descarte estricto ante cualquier `None`/error), y verificar con tests unitarios en `backend/test_multi_strategy.py` para normalización, fallback P/E, `trailingPE <= 0` sin fallback y descarte por `None`.
- [x] 2.3 Implementar el Score Compuesto 0–100 (30% P/E, 25% ROE, 25% Revenue Growth YoY, 20% RSI), selección Top 5 y formato unificado (`target = None`, `stop_loss = round(close_price * 0.88, 2)` y `strategy_props` completo), y verificar con test unitario en `backend/test_multi_strategy.py` validando ranking Top 5 y contrato exacto de claves.

## 3. Integración Multi-Estrategia y Ciclo de Vida (`backend/data_loader.py`)

- [x] 3.1 Extender `evaluate_open_trades` (`backend/data_loader.py`) para descargar `period="1y"` cuando `strategy == "garp"` y aplicar la evaluación conservadora anti *look-ahead*: (1) stop intradía `low_today <= active_stop` (`"TRAILING_STOP"` si `trailing_activated`, `"SL"` si no), (2) salida estructural tras 2 cierres consecutivos `< SMA_200` (`exit_reason = "SL"`, `exit_price = round(close_today, 2)`, `strategy_props.exit_trigger = "sma200_break"`, `consecutive_below_sma200 = 2`), (3) ratchet de `highest_high`, activación de trailing en `+15%` (`highest_high * 0.90`), actualización de `active_stop`, `consecutive_below_sma200` y `stop_loss`, con manejo seguro ante `< 201` velas; verificar con tests unitarios en `backend/test_multi_strategy.py` validando `history(period="1y")` y todos los escenarios de cierre y ratchet.
- [x] 3.2 Extender `append_new_trades` (`backend/data_loader.py`) para inicializar el contrato `strategy_props` de `garp` (`initial_stop`, `active_stop`, `highest_high`, `trailing_activated = False`, `trailing_activation_price`, `trailing_activation_pct = 15.0`, `trailing_distance_pct = 10.0`, `consecutive_below_sma200 = 0`, `sma_200_at_entry`, `pe_ratio`, `pe_source`, `roe_pct`, `debt_to_equity`, `revenue_growth_pct`), y verificar con test unitario en `backend/test_multi_strategy.py` el cupo independiente de 5 posiciones abiertas (Portfolio Heat) y `target = None`.
- [x] 3.3 Registrar `"garp"` en `ENABLED_STRATEGIES = ["kotegawa", "turtle", "garp"]` e integrar `run_garp_strategy(df_historico)` en el loop `__main__` de `backend/data_loader.py`, verificando con test unitario en `backend/test_multi_strategy.py` la persistencia de candidatos `garp` en `persist_screener_candidates` con `target = None`.

## 4. Verificación de Integración y Prerrequisito de BD

- [x] 4.1 Ejecutar la suite completa `python -m unittest discover -s backend -p "test_*.py" -v` y confirmar que todas las pruebas de `kotegawa`, `turtle` y `garp` pasan sin regresiones.
- [x] 4.2 Confirmar que el `ALTER TABLE` manual en Supabase sobre `check_candidates_target_by_strategy` y `check_target_by_strategy` fue aplicado antes del deploy para admitir `strategy = 'garp'` con `target IS NULL`.
