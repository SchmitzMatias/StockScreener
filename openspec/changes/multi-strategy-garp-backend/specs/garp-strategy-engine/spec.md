# Spec Delta

## Purpose

Provee un motor cuantitativo híbrido (técnico vectorizado + fundamental estricto) para la estrategia GARP + Pullback sobre el universo del S&P 500, generando candidatos rankeados con métricas normalizadas y parámetros iniciales de riesgo en `strategy_props`.

## ADDED Requirements

### Requirement: Vectorized GARP Technical Pullback Screening
The system SHALL evaluate the S&P 500 historical OHLCV batch (`250d`) in a vectorized manner to filter tickers in an established uptrend experiencing a confirmed pullback.

#### Scenario: Selecting valid GARP technical survivors
- **WHEN** the GARP engine processes the batch historical OHLCV dataset containing `Open`, `High`, `Low`, and `Close`
- **THEN** it computes `SMA_50`, `SMA_200`, and Wilder `RSI_14` per ticker and selects only tickers whose latest session satisfies `Close > SMA_200`, `SMA_50 > SMA_200`, `Low <= SMA_50 * 1.02`, `RSI_14 <= 48`, and `Close > Open`.

#### Scenario: Rejecting tickers with insufficient history, missing OHLC columns, or NaN indicators
- **WHEN** the batch dataset omits a required column (`Open`, `High`, `Low`, `Close`), or a ticker has fewer than 200 valid sessions or yields `NaN` in `Open`, `Low`, `Close`, `SMA_50`, `SMA_200`, or `RSI_14`
- **THEN** the engine excludes that ticker (or returns an empty list if required columns are absent) without raising an unhandled exception.

#### Scenario: Handling zero-loss RSI edge case
- **WHEN** a ticker's `RSI_14` calculation encounters `avg_loss == 0` with `avg_gain > 0`
- **THEN** the RSI value resolves to `100.0` instead of `NaN`, ensuring the ticker is cleanly rejected by the `RSI_14 <= 48` filter.

### Requirement: Strict Fundamental Filtering and Unit Normalization
The system SHALL fetch fundamental metrics only for technical survivors, normalize provider units before threshold comparison, and strictly reject tickers missing any required metric.

#### Scenario: Normalizing yfinance units and passing fundamental thresholds
- **WHEN** a technical survivor has non-null `returnOnEquity`, `debtToEquity`, `revenueGrowth`, and P/E (`trailingPE` or fallback `forwardPE`)
- **THEN** the engine normalizes `roe_pct = returnOnEquity * 100`, `revenue_growth_pct = revenueGrowth * 100`, and `debt_to_equity = debtToEquity / 100`, and retains the ticker only when `0 < pe_ratio <= 30.0`, `roe_pct >= 15.0`, `0 <= debt_to_equity <= 1.5`, and `revenue_growth_pct >= 8.0`.

#### Scenario: P/E source resolution with trailingPE primary and forwardPE fallback
- **WHEN** `trailingPE` is present (not `None`) for a technical survivor
- **THEN** the engine uses `trailingPE` and records `pe_source = "trailing"` without falling back to `forwardPE` even if `trailingPE <= 0` or `> 30`.

#### Scenario: Fallback to forwardPE when trailingPE is missing
- **WHEN** `trailingPE` is `None` and `forwardPE` is present for a technical survivor
- **THEN** the engine uses `forwardPE` as `pe_ratio` and records `pe_source = "forward"`.

#### Scenario: Strict rejection when any fundamental metric is missing or invalid
- **WHEN** any of P/E (both `trailingPE` and `forwardPE` missing), `returnOnEquity`, `debtToEquity`, or `revenueGrowth` is `None`, non-numeric, `NaN`, or unavailable due to a provider error
- **THEN** the engine discards that ticker without halting evaluation of the remaining survivors.

### Requirement: Composite GARP Scoring and Unified Candidate Payload
The system SHALL rank qualifying GARP candidates by a 0–100 composite score (Top 5) and format each candidate under the unified multi-strategy contract with `target = null` and normalized `strategy_props`.

#### Scenario: Computing the 0-100 composite score and selecting Top 5
- **WHEN** one or more tickers pass both technical and fundamental GARP filters
- **THEN** the engine scores each ticker from `0` to `100` by weighting 30% Valuation (`max(0, (30 - pe_ratio) / 30) * 30`), 25% Quality (`min(roe_pct / 40.0, 1.0) * 25`), 25% Growth (`min(revenue_growth_pct / 30.0, 1.0) * 25`), and 20% Technical Timing (`max(0, min(1, (48 - rsi_14) / 18)) * 20`), and returns up to the Top 5 sorted by descending `score`.

#### Scenario: Formatting GARP candidate fields and strategy_props
- **WHEN** the engine emits a qualifying GARP candidate
- **THEN** it outputs `ticker`, `close_price`, `score`, `target = null`, `stop_loss = round(close_price * 0.88, 2)`, and `strategy_props` containing `sma_50`, `sma_200`, `rsi_14`, `pe_ratio`, `pe_source`, `roe_pct`, `debt_to_equity`, `revenue_growth_pct`, `initial_stop_pct = 12.0`, `trailing_activation_pct = 15.0`, and `trailing_distance_pct = 10.0`.
