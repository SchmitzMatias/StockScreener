# Spec Delta

## MODIFIED Requirements

### Requirement: Screener Candidates Relational Ingestion
The system SHALL persist ranked top candidate stocks into the `screener_candidates` table per enabled strategy, preserving universal columns and strategy-specific metrics in `strategy_props`.

#### Scenario: Unified target calculation and candidate ingestion
- **WHEN** top candidate stocks are selected by the `kotegawa` scoring engine
- **THEN** each candidate target is calculated once using the RRR 1:0.85 rule (`close_price + (close_price - stop_loss) * 0.85`), and records are inserted with universal columns (`created_at`, `ticker`, `strategy = 'kotegawa'`, `close_price`, `score`, `target`, `stop_loss`) and Kotegawa metrics (`rsi`, `z_score`, `atr_14`) in `strategy_props`.

#### Scenario: Candidate ingestion for Turtle without fixed target
- **WHEN** top candidate stocks are selected by the `turtle` engine
- **THEN** records are inserted into `screener_candidates` with `strategy = 'turtle'`, `target = null`, `stop_loss` set to `2N` below `close_price`, `score` set to `ATR_Pct`, and Turtle technical metrics inside `strategy_props` without creating duplicate `(created_at, ticker, strategy)` entries.

#### Scenario: Candidate ingestion for GARP without fixed target
- **WHEN** top candidate stocks are selected by the `garp` engine
- **THEN** records are inserted into `screener_candidates` with `strategy = 'garp'`, `target = null`, `stop_loss` set to `12%` below `close_price`, `score` set to the 0–100 composite GARP score, and normalized GARP technical/fundamental metrics inside `strategy_props` without creating duplicate `(created_at, ticker, strategy)` entries.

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

#### Scenario: Evaluating open GARP mock trades against active stop before updating highest high
- **WHEN** the daily pipeline evaluates an open GARP mock trade (`status = 'OPEN'`, `taken = false`, `strategy = 'garp'`)
- **THEN** it fetches `1y` of daily history and first checks `low_today <= active_stop` (using the `active_stop` active at session start, before incorporating `high_today`), closing the position with `exit_price = active_stop` and `exit_reason = 'TRAILING_STOP'` if `trailing_activated` is `true` or `'SL'` if `trailing_activated` is `false`.

#### Scenario: Structural exit for GARP after two consecutive closes below SMA 200
- **WHEN** an open GARP mock trade survives the intraday stop check, the `1y` history has at least 201 valid sessions, and both `close_today < sma200_today` and `close_prev < sma200_prev`
- **THEN** the pipeline closes the position (`status = 'CLOSED'`) with `exit_price = round(close_today, 2)`, `exit_reason = 'SL'`, and sets `strategy_props.consecutive_below_sma200 = 2` and `strategy_props.exit_trigger = 'sma200_break'`.

#### Scenario: Ratcheting highest high and activating trailing stop for surviving GARP trades
- **WHEN** an open GARP mock trade survives both the intraday stop check and the SMA 200 structural check
- **THEN** the pipeline updates `highest_high = max(highest_high, high_today)`, activates trailing (`trailing_activated = true`) once `highest_high >= entry_price * 1.15`, raises `active_stop = max(active_stop, round(highest_high * 0.90, 2))` when trailing is active, updates `consecutive_below_sma200` (`1` if `close_today < sma200_today`, else `0`), and persists `stop_loss = active_stop` and updated `strategy_props` if any tracked value changed.

#### Scenario: Insufficient history for GARP SMA 200 structural check
- **WHEN** the `1y` history fetched for an open GARP mock trade has fewer than 201 sessions or yields `NaN` for `SMA_200`
- **THEN** the pipeline logs a warning and skips only the SMA 200 structural exit check while still executing the intraday stop check and trailing stop ratchet without raising an unhandled exception.

#### Scenario: Opening new mock trades with unified target
- **WHEN** the day's candidate scan is complete for a strategy and slots are available
- **THEN** the system copies the candidate's exact `target` (including `null` for `turtle` and `garp`) and `stop_loss` without recalculation, initializes `strategy_props` (including Turtle unit/pyramid state when `strategy = 'turtle'` and GARP stop/trailing/SMA200 state when `strategy = 'garp'`), and inserts records in `trades` with `status = 'OPEN'` and `taken = false`.

#### Scenario: Initializing Turtle System 2 mock trade props
- **WHEN** a new Turtle mock trade is inserted from a candidate
- **THEN** its `strategy_props` contains `n_at_entry`, `initial_entry_price`, `units = 1`, `max_units = 4`, `unit_fills = [entry_price]`, `stop_2n`, `trailing_stop` (from the candidate's `donchian_exit_low`, or `stop_loss` when absent), `next_pyramid_price`, `donchian_entry_high_at_entry` (from the candidate's `donchian_entry_high`), and `turtle_system = "S2"`, and does not contain `trailing_stop_10d` or `donchian_high_20_entry`.

#### Scenario: Initializing GARP mock trade props
- **WHEN** a new GARP mock trade is inserted from a candidate
- **THEN** its `strategy_props` contains `initial_stop` (`stop_loss`), `active_stop` (`stop_loss`), `highest_high` (`entry_price`), `trailing_activated = false`, `trailing_activation_price` (`round(entry_price * 1.15, 2)`), `trailing_activation_pct = 15.0`, `trailing_distance_pct = 10.0`, `consecutive_below_sma200 = 0`, `sma_200_at_entry`, `pe_ratio`, `pe_source`, `roe_pct`, `debt_to_equity`, and `revenue_growth_pct`.

### Requirement: Multi-Strategy Pipeline Execution Loop
The system SHALL execute all enabled quantitative strategies sequentially over a single shared S&P 500 historical batch download (`period = "250d"`) per daily pipeline run.

#### Scenario: Iterating enabled strategies in daily pipeline
- **WHEN** the daily backend pipeline runs
- **THEN** it executes `evaluate_open_trades` first, downloads S&P 500 `250d` history once, runs `kotegawa`, `turtle`, and `garp` engines sequentially, persists candidates and mock trades per strategy, and updates `market_metadata`.
