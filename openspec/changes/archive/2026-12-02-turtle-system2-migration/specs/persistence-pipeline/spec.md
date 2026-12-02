# Spec Delta

## MODIFIED Requirements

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
