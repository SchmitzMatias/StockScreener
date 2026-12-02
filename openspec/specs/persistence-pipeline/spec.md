# persistence-pipeline Specification

## Purpose

Provides automated relational persistence for market conditions, technical screener candidates, and backtest simulated trade lifecycles into Supabase PostgreSQL.

## Requirements

### Requirement: Automated Market Metadata Persistence
The system SHALL persist aggregated macroeconomic market conditions into the `market_metadata` table upon every pipeline run.

#### Scenario: Successful metadata upsert
- **WHEN** the quantitative pipeline completes metric calculations for SPY, VIX, and S&P 500 breadth (% above SMA20)
- **THEN** it executes an idempotent upsert on record `id = 1` in `market_metadata` including `last_run`, `spy_price`, `spy_change`, `spy_history`, `vix_price`, `vix_change`, and `sma20_bull_pct`.

### Requirement: Screener Candidates Relational Ingestion
The system SHALL persist ranked top candidate stocks into the `screener_candidates` table per enabled strategy, preserving universal columns and strategy-specific metrics in `strategy_props`.

#### Scenario: Unified target calculation and candidate ingestion
- **WHEN** top candidate stocks are selected by the `kotegawa` scoring engine
- **THEN** each candidate target is calculated once using the RRR 1:0.85 rule (`close_price + (close_price - stop_loss) * 0.85`), and records are inserted with universal columns (`created_at`, `ticker`, `strategy = 'kotegawa'`, `close_price`, `score`, `target`, `stop_loss`) and Kotegawa metrics (`rsi`, `z_score`, `atr_14`) in `strategy_props`.

#### Scenario: Candidate ingestion for Turtle without fixed target
- **WHEN** top candidate stocks are selected by the `turtle` engine
- **THEN** records are inserted into `screener_candidates` with `strategy = 'turtle'`, `target = null`, `stop_loss` set to `2N` below `close_price`, `score` set to `ATR_Pct`, and Turtle technical metrics inside `strategy_props` without creating duplicate `(created_at, ticker, strategy)` entries.

### Requirement: Simulated Trade Lifecycle Management
The system SHALL autonomously manage the opening, monitoring, pyramiding, and closing of backtest mock trades (`taken = false`) in the `trades` table according to each trade's `strategy`.

#### Scenario: Evaluating open mock trades against daily High/Low
- **WHEN** the daily pipeline evaluates an open mock trade (`status = 'OPEN'`, `taken = false`, `strategy = 'kotegawa'`)
- **THEN** it checks daily market price extremes and updates touched positions to `status = 'CLOSED'` with `exit_date`, `exit_price`, `exit_reason` (`TP` or `SL`), `pnl_percent`, and `days_held`.

#### Scenario: Evaluating open Turtle mock trades for 2N Stop or 10-day Donchian Trailing Stop
- **WHEN** the daily pipeline evaluates an open Turtle mock trade (`status = 'OPEN'`, `taken = false`, `strategy = 'turtle'`) under System 2 (superseding the legacy 10-day window)
- **THEN** it fetches recent daily history (`3mo`) to compute the prior 20-day Donchian Low (minimum Low of the 20 sessions before the current session), and if the session `Low <= max(stop_2n, donchian_low_20)`, it closes the full position (`status = 'CLOSED'`) with `exit_reason = 'TRAILING_STOP'` (if triggered by the 20-day Donchian Low) or `'SL'` (if triggered by `stop_2n`), computing `pnl_percent` against the current weighted `entry_price`.

#### Scenario: Insufficient history for the 20-day Donchian Low
- **WHEN** the fetched history for an open Turtle mock trade has fewer than 21 sessions or yields `NaN` for the 20-day Donchian Low
- **THEN** the pipeline uses the trade's persisted `strategy_props.trailing_stop` (or `stop_loss` when absent) as the trailing level for that session instead of failing.

#### Scenario: Pyramiding open Turtle mock trades up to 4 units
- **WHEN** an open Turtle mock trade survives the daily stop check and the session `High >= next_pyramid_price` while `units < 4`
- **THEN** the pipeline simulates adding unit(s) at `next_pyramid_price` intervals of `+0.5N` (up to `max_units = 4`), updates the same `trades` row with the new weighted average `entry_price`, raises `stop_2n` to `2N` below the latest unit fill, updates `stop_loss = max(stop_2n, donchian_low_20)`, and persists `units`, `unit_fills`, `trailing_stop` (the 20-day Donchian Low), and `next_pyramid_price` in `strategy_props`.

#### Scenario: Opening new mock trades with unified target
- **WHEN** the day's candidate scan is complete for a strategy and slots are available
- **THEN** the system copies the candidate's exact `target` (including `null` for `turtle`) and `stop_loss` without recalculation, initializes `strategy_props` (including Turtle unit/pyramid state when `strategy = 'turtle'`), and inserts records in `trades` with `status = 'OPEN'` and `taken = false`.

#### Scenario: Initializing Turtle System 2 mock trade props
- **WHEN** a new Turtle mock trade is inserted from a candidate
- **THEN** its `strategy_props` contains `n_at_entry`, `initial_entry_price`, `units = 1`, `max_units = 4`, `unit_fills = [entry_price]`, `stop_2n`, `trailing_stop` (from the candidate's `donchian_exit_low`, or `stop_loss` when absent), `next_pyramid_price`, `donchian_entry_high_at_entry` (from the candidate's `donchian_entry_high`), and `turtle_system = "S2"`, and does not contain `trailing_stop_10d` or `donchian_high_20_entry`.

### Requirement: Data Sanitization and Type Safety
The system SHALL sanitize numerical datasets prior to database insertion, eliminating incompatible values.

#### Scenario: Handling non-compliant float and null values
- **WHEN** calculations yield `NaN`, `Infinity`, or NumPy types (`float64`, `bool_`)
- **THEN** the pipeline converts `NaN` and `Inf` to PostgreSQL `null` equivalents and casts NumPy scalars to native Python primitives before executing Supabase queries.

### Requirement: Complete SPY History JSONB Persistence in Market Metadata
The system SHALL store the historical SPY closing price array (~20-22 trading sessions) into the `spy_history` `JSONB` column of `public.market_metadata` on every pipeline run and migration execution without omitting it during fallback retries.

#### Scenario: Upserting spy_history array in daily pipeline
- **WHEN** the backend metadata persistence step executes (`persist_market_metadata`)
- **THEN** `spy_history` is included in the base payload as a sanitized JSON-compatible numeric array alongside `vix_price`, `vix_change`, `sma20_bull_pct`, `spy_price`, and `spy_change` so fallback retries never strip historical prices

#### Scenario: Schema patch compatibility in Supabase
- **WHEN** the SQL schema migration is applied to `public.market_metadata`
- **THEN** the `spy_history` (`JSONB DEFAULT '[]'::jsonb`) and `last_run` (`TEXT`) columns exist and the PostgREST schema cache is reloaded via `NOTIFY pgrst, 'reload schema'`

### Requirement: Multi-Strategy Pipeline Execution Loop
The system SHALL execute all enabled quantitative strategies sequentially over a single shared S&P 500 historical batch download (`period = "250d"`) per daily pipeline run.

#### Scenario: Iterating enabled strategies in daily pipeline
- **WHEN** the daily backend pipeline runs
- **THEN** it executes `evaluate_open_trades` first, downloads S&P 500 `250d` history once, runs both `kotegawa` and `turtle` engines, persists candidates and mock trades per strategy, and updates `market_metadata`.

### Requirement: Portfolio Heat Concurrency Limit
The system SHALL enforce a strict maximum of `5` concurrent open theoretical trades (`status = 'OPEN'`, `taken = false`) per strategy when opening new mock positions.

#### Scenario: Capping new mock trades to available portfolio slots
- **WHEN** a strategy already has `4` open mock trades and the screener produces `5` new candidates
- **THEN** the pipeline excludes tickers already `OPEN` for that strategy and inserts only the top `1` eligible candidate by descending `score` so total open mock trades do not exceed `5`.

#### Scenario: Blocking new mock trades when Portfolio Heat is full
- **WHEN** a strategy already has `5` open mock trades (`status = 'OPEN'`, `taken = false`)
- **THEN** the pipeline opens `0` new mock trades for that strategy while still persisting the day's candidates in `screener_candidates`.
