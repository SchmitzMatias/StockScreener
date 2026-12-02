# Design

## Context

See proposal.md (Why) for the motivation. Today the System 1 windows are hard-coded literals in two places: `turtle_engine.py` (`rolling(20)` / `rolling(10)`) and `data_loader.evaluate_open_trades` (`rolling(10)`, `len >= 11`, `period="1mo"`). The window-specific key names (`donchian_high_20`, `donchian_low_10`, `trailing_stop_10d`, `donchian_high_20_entry`) also appear in `append_new_trades`, `TradeEntryForm.tsx`, `PyramidTradeModal.tsx`, `DashboardTables.tsx` and the tests. The operator will delete every `strategy = 'turtle'` row in `trades` and `screener_candidates` before the first System 2 run, so no data in the new format coexists with data in the old one.

## Goals / Non-Goals

**Goals:**
- Keep the 55/20 windows in a single place in the backend, so a later retune is a one-line change.
- Use key names that do not encode the window size; the windows are recorded as metadata instead.
- Keep the code clean, with no read paths for legacy keys.

**Non-Goals:**
- Configuring the windows at runtime (env or DB). Module constants are enough.
- A SQL migration or backfill script. The manual DELETE replaces it.
- Changing the trailing behavior of real trades (`taken = true`); the backend still does not evaluate them.

## Decisions

### D1. Window constants in `turtle_engine.py`, imported by `data_loader.py`
`ENTRY_WINDOW = 55` and `EXIT_WINDOW = 20` are defined at module level in `turtle_engine.py`. `data_loader.evaluate_open_trades` imports `EXIT_WINDOW` and derives the minimum bar count as `EXIT_WINDOW + 1`, since `shift(1)` drops one bar. The candidate's `entry_window` / `exit_window` metadata is written from those same constants.
- *Alternative:* duplicate the literals in each file. Rejected, because the two files could drift apart, which is the bug this change fixes.
- *Note:* `data_loader.py` already imports `run_turtle_strategy` lazily inside `__main__`. Importing the constants at module level is safe, because `turtle_engine` only depends on pandas and numpy (no circular import).

### D2. Indicator column names `High_55` / `Low_20`
Inside the engine, the intermediate DataFrame columns use the explicit names `High_55` / `Low_20`. They match the spec vocabulary and never leave the function, so the persisted contract stays generic (D3). The names can be built from the constants (`f"High_{ENTRY_WINDOW}"`) or written literally. Both are acceptable, and the literal form reads better.

### D3. Generic `strategy_props` contract
| Scope | Removed | Added |
|---|---|---|
| Candidate | `donchian_high_20`, `donchian_low_10` | `donchian_entry_high`, `donchian_exit_low`, `entry_window: 55`, `exit_window: 20` |
| Trade (mock and real) | `trailing_stop_10d`, `donchian_high_20_entry` | `trailing_stop`, `donchian_entry_high_at_entry`, `turtle_system: "S2"` |

The unchanged keys (`n_value`, `atr_20`, `atr_pct`, `sma_200`, `avg_vol_20`, `stop_distance_n`, `pyramid_triggers`, `n_at_entry`, `units`, `max_units`, `unit_fills`, `stop_2n`, `next_pyramid_price`, `initial_entry_price`) keep their current names.
- *Alternative:* explicit names like `_55` / `_20`. Rejected by the operator, because a future retune would force another rename.
- **No legacy fallbacks:** Python and TypeScript read only the new keys. The existing defaults that fall back to the trade's own `stop_loss` when `trailing_stop` is absent stay in place. That is a defensive default, not legacy compatibility.

### D4. Download period `3mo` for open-trade evaluation
The 20-day low with `shift(1)` needs 21 bars. `1mo` returns about 20–22, `2mo` about 40–43, and `3mo` about 60–63. `3mo` covers holidays and yfinance gaps comfortably, at negligible cost (one call per open turtle mock, at most 5).
- *Alternative:* `2mo`. Also correct, but with a smaller margin. Rejected in favor of robustness.

### D5. Frontend typing
In the `Top5Candidate.strategy_props` interface (`DashboardTables.tsx`), `donchian_high_20` / `donchian_low_10` are replaced by `donchian_entry_high`, `donchian_exit_low`, `entry_window`, `exit_window`. Local variables such as `trailingStop10d` / `high20` are renamed (`trailingStop`, `entryHigh`) so the old vocabulary leaves the codebase.

## Risks / Trade-offs

- [Turtle rows left in Supabase after the manual DELETE are read without legacy keys: trades would fall back to `stop_loss` as trailing and Breakout would render `-`] → The DELETE is listed as a mandatory pre-deploy step in tasks.md; a verification query (`select count(*) ... where strategy = 'turtle'`) must return 0 before the first S2 run.
- [Fewer signals: a 55-day breakout fires much less often than a 20-day one, so some days the Turtle Top 5 will be empty] → This is the intended behavior. The engine already logs "Las Tortugas esperan" and returns `[]`.
- [Wider trailing stop (20d), so larger giveback per trade] → An accepted trade-off of System 2, and part of the edge being measured.
- [The `_make_batch_df` test fixture may not produce a 55-day breakout for T1–T5] → tasks.md includes checking and adjusting the fixture so the last close sits above the prior 55-day high.
- [OpenSpec archive ordering: `turtle-strategy-engine` exists only inside the unarchived `multi-strategy-turtle-backend` change] → Archive that change first. This only blocks archiving, not implementation.

## Migration Plan

1. Implement and pass the tests locally (no DB interaction).
2. The operator runs the manual DELETE of `strategy = 'turtle'` in `public.trades` and `public.screener_candidates`, then verifies the count is 0.
3. Deploy (merge). The next `daily_run.yml` execution produces S2 candidates and mocks.
4. **Rollback:** revert the commit. The S2 rows created in the meantime would then hold keys that the reverted S1 code does not read. Repeat the turtle DELETE if a rollback happens.
