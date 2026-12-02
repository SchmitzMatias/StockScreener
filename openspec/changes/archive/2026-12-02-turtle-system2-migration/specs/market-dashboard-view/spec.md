# Spec Delta

## MODIFIED Requirements

### Requirement: Global Strategy Selector and Dynamic Column Rendering
The frontend SHALL maintain a top-level `activeStrategy` state (`'kotegawa' | 'turtle'`, defaulting to `'kotegawa'`) controllable from the Header, and dynamically adapt table columns to render `strategy_props` JSONB fields when `'turtle'` is selected.

#### Scenario: Switching active strategy from the Header selector
- **WHEN** the user selects `'turtle'` or `'kotegawa'` in the Header strategy selector
- **THEN** the dashboard clears any transient candidate or modal selection, re-fetches `screener_candidates` and `trades` filtered by `strategy = activeStrategy`, and updates table columns accordingly.

#### Scenario: Rendering Today's Top 5 columns for Turtle strategy
- **WHEN** `activeStrategy` is `'turtle'` and `Today's top 5` renders candidate rows
- **THEN** the table displays `Ticker`, `Close`, `Breakout 55d` (`strategy_props.donchian_entry_high`), `N (ATR%)` (`strategy_props.n_value` and `strategy_props.atr_pct`), `Stop (2N)` (`stop_loss`), and `Action` (when authenticated), with `-` fallback for missing fields.

#### Scenario: Rendering Live Positions columns for Turtle strategy
- **WHEN** `activeStrategy` is `'turtle'` and `Live Positions` renders open real trades
- **THEN** the `TARGET` column is replaced with `UNITS` (e.g., `2/4` from `strategy_props.units` and `strategy_props.max_units`) and `NEXT PYRAMID` (`strategy_props.next_pyramid_price`, or `Max` when `units >= max_units`).
