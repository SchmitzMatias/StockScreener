import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))

import data_loader
from garp_engine import calculate_garp_score, run_garp_strategy
from technical_analysis import calculate_rsi
from turtle_engine import run_turtle_strategy


def _make_batch_df(ticker_specs):
    """Construye un DataFrame MultiIndex (Ticker, Field) compatible con yf.download(group_by='ticker')."""
    dates = pd.date_range("2025-01-01", periods=220, freq="B")
    frames = {}
    for ticker, spec in ticker_specs.items():
        n_rows = spec.get("rows", 220)
        base = spec.get("base", 100.0)
        tr_range = spec.get("tr", 2.0)
        vol = spec.get("vol", 2_000_000)
        last_close = spec.get("last_close", base + 10.0)

        closes = np.full(n_rows, base, dtype=float)
        highs = closes + (tr_range / 2.0)
        lows = closes - (tr_range / 2.0)
        vols = np.full(n_rows, vol, dtype=float)

        spike_high = spec.get("spike_high")
        spike_offset = spec.get("spike_offset")
        if spike_high is not None and spike_offset is not None and spike_offset < n_rows:
            highs[-1 - spike_offset] = spike_high

        closes[-1] = last_close
        highs[-1] = last_close + (tr_range / 2.0)
        lows[-1] = last_close - (tr_range / 2.0)

        df_t = pd.DataFrame(
            {
                "Open": closes,
                "High": highs,
                "Low": lows,
                "Close": closes,
                "Volume": vols,
            },
            index=dates[-n_rows:],
        )
        frames[ticker] = df_t

    return pd.concat(frames, axis=1, sort=True)


class FakeSupabaseQuery:
    def __init__(self, table_name, storage):
        self.table_name = table_name
        self.storage = storage
        self._filters = []
        self._op = "select"
        self._payload = None

    def select(self, *_args):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def _matches(self, row):
        return all(row.get(col) == val for col, val in self._filters)

    def execute(self):
        rows = self.storage.setdefault(self.table_name, [])
        if self._op == "select":
            return SimpleNamespace(data=[dict(r) for r in rows if self._matches(r)])
        if self._op == "insert":
            new_row = dict(self._payload)
            new_row.setdefault("id", len(rows) + 1)
            rows.append(new_row)
            return SimpleNamespace(data=[new_row])
        if self._op == "update":
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return SimpleNamespace(data=updated)
        return SimpleNamespace(data=[])


class FakeSupabaseClient:
    def __init__(self, initial_data=None):
        self.storage = {
            "trades": list((initial_data or {}).get("trades", [])),
            "screener_candidates": list((initial_data or {}).get("screener_candidates", [])),
        }

    def table(self, name):
        return FakeSupabaseQuery(name, self.storage)


class TestTurtleEngine(unittest.TestCase):
    def test_filtering_and_ranking_top5_and_schema(self):
        specs = {
            "SHORT": {"rows": 150, "base": 100.0, "tr": 2.0, "vol": 2_000_000, "last_close": 120.0},
            "LOWVOL": {"rows": 220, "base": 100.0, "tr": 2.0, "vol": 500_000, "last_close": 120.0},
            "HIGHATR": {"rows": 220, "base": 100.0, "tr": 12.0, "vol": 2_000_000, "last_close": 120.0},
            "NOBREAK": {"rows": 220, "base": 100.0, "tr": 2.0, "vol": 2_000_000, "last_close": 99.0},
            "BREAK20ONLY": {
                "rows": 220,
                "base": 100.0,
                "tr": 2.0,
                "vol": 2_000_000,
                "last_close": 110.0,
                "spike_high": 115.0,
                "spike_offset": 30,
            },
            "T1": {"rows": 220, "base": 100.0, "tr": 2.0, "vol": 2_000_000, "last_close": 110.0},
            "T2": {"rows": 220, "base": 100.0, "tr": 4.0, "vol": 2_000_000, "last_close": 110.0},
            "T3": {"rows": 220, "base": 100.0, "tr": 6.0, "vol": 2_000_000, "last_close": 110.0},
            "T4": {"rows": 220, "base": 100.0, "tr": 8.0, "vol": 2_000_000, "last_close": 110.0},
            "T5": {"rows": 220, "base": 100.0, "tr": 9.0, "vol": 2_000_000, "last_close": 110.0},
            "T6": {"rows": 220, "base": 100.0, "tr": 1.0, "vol": 2_000_000, "last_close": 110.0},
        }
        df_raw = _make_batch_df(specs)
        results = run_turtle_strategy(df_raw)

        self.assertEqual(len(results), 5)
        self.assertEqual([r["ticker"] for r in results], ["T5", "T4", "T3", "T2", "T1"])

        top = results[0]
        self.assertIsNone(top["target"])
        self.assertEqual(top["close_price"], 110.0)
        self.assertLess(top["stop_loss"], top["close_price"])

        props = top["strategy_props"]
        for key in [
            "n_value",
            "atr_20",
            "atr_pct",
            "donchian_entry_high",
            "donchian_exit_low",
            "entry_window",
            "exit_window",
            "sma_200",
            "avg_vol_20",
            "stop_distance_n",
            "pyramid_triggers",
        ]:
            self.assertIn(key, props)

        self.assertEqual(props["entry_window"], 55)
        self.assertEqual(props["exit_window"], 20)
        self.assertNotIn("donchian_high_20", props)
        self.assertNotIn("donchian_low_10", props)
        self.assertNotIn("BREAK20ONLY", [r["ticker"] for r in results])
        self.assertEqual(set(props["pyramid_triggers"].keys()), {"unit_2", "unit_3", "unit_4"})


class TestDataLoaderMultiStrategy(unittest.TestCase):
    def _make_history_df(self, low_prev, low_today, high_today, periods=30):
        dates = pd.date_range("2025-10-01", periods=periods, freq="B")
        lows = np.full(periods, low_prev, dtype=float)
        highs = np.full(periods, low_prev + 5.0, dtype=float)
        lows[-1] = low_today
        highs[-1] = high_today
        return pd.DataFrame({"High": highs, "Low": lows, "Close": highs - 1.0}, index=dates)

    def test_evaluate_open_trades_turtle_trailing_stop_sl_and_pyramiding(self):
        client = FakeSupabaseClient({
            "trades": [
                # 1. Cierre por TRAILING_STOP (Donchian 20d = 105 > stop_2n = 96, low_today = 104)
                {
                    "id": 1,
                    "ticker": "NVDA",
                    "strategy": "turtle",
                    "taken": False,
                    "status": "OPEN",
                    "entry_date": "2025-10-01",
                    "entry_price": 100.0,
                    "target": None,
                    "stop_loss": 96.0,
                    "strategy_props": {
                        "n_at_entry": 2.0,
                        "units": 1,
                        "max_units": 4,
                        "unit_fills": [100.0],
                        "stop_2n": 96.0,
                        "trailing_stop": 105.0,
                        "next_pyramid_price": 101.0,
                    },
                },
                # 2. Cierre por SL 2N (stop_2n = 96 > donchian_20d = 90, low_today = 95)
                {
                    "id": 2,
                    "ticker": "AMD",
                    "strategy": "turtle",
                    "taken": False,
                    "status": "OPEN",
                    "entry_date": "2025-10-01",
                    "entry_price": 100.0,
                    "target": None,
                    "stop_loss": 96.0,
                    "strategy_props": {
                        "n_at_entry": 2.0,
                        "units": 1,
                        "max_units": 4,
                        "unit_fills": [100.0],
                        "stop_2n": 96.0,
                        "trailing_stop": 90.0,
                        "next_pyramid_price": 101.0,
                    },
                },
                # 3. Piramidación en misma fila (entry=100, N=2 -> pyr=101, high_today=101.5)
                {
                    "id": 3,
                    "ticker": "MSFT",
                    "strategy": "turtle",
                    "taken": False,
                    "status": "OPEN",
                    "entry_date": "2025-10-01",
                    "entry_price": 100.0,
                    "target": None,
                    "stop_loss": 96.0,
                    "strategy_props": {
                        "n_at_entry": 2.0,
                        "units": 1,
                        "max_units": 4,
                        "unit_fills": [100.0],
                        "stop_2n": 96.0,
                        "trailing_stop": 95.0,
                        "next_pyramid_price": 101.0,
                    },
                },
                # 4. Historia insuficiente (< 21 velas): usa fallback a strategy_props.trailing_stop (102.0)
                {
                    "id": 4,
                    "ticker": "SHORT_HIST",
                    "strategy": "turtle",
                    "taken": False,
                    "status": "OPEN",
                    "entry_date": "2025-10-01",
                    "entry_price": 100.0,
                    "target": None,
                    "stop_loss": 96.0,
                    "strategy_props": {
                        "n_at_entry": 2.0,
                        "units": 1,
                        "max_units": 4,
                        "unit_fills": [100.0],
                        "stop_2n": 96.0,
                        "trailing_stop": 102.0,
                        "next_pyramid_price": 101.0,
                    },
                },
            ]
        })

        histories = {
            "NVDA": self._make_history_df(low_prev=105.0, low_today=104.0, high_today=108.0),
            "AMD": self._make_history_df(low_prev=90.0, low_today=95.0, high_today=99.0),
            "MSFT": self._make_history_df(low_prev=95.0, low_today=99.5, high_today=101.5),
            "SHORT_HIST": self._make_history_df(low_prev=80.0, low_today=101.0, high_today=105.0, periods=15),
        }
        ticker_mocks = {}

        def fake_ticker(sym):
            m = MagicMock()
            m.history.return_value = histories[sym]
            ticker_mocks[sym] = m
            return m

        with patch.object(data_loader.yf, "Ticker", side_effect=fake_ticker):
            closed = data_loader.evaluate_open_trades(client)

        for sym, m in ticker_mocks.items():
            m.history.assert_called_once_with(period="3mo")

        self.assertEqual(len(closed), 3)
        nvda = client.storage["trades"][0]
        self.assertEqual(nvda["status"], "CLOSED")
        self.assertEqual(nvda["exit_reason"], "TRAILING_STOP")
        self.assertEqual(nvda["exit_price"], 105.0)

        amd = client.storage["trades"][1]
        self.assertEqual(amd["status"], "CLOSED")
        self.assertEqual(amd["exit_reason"], "SL")
        self.assertEqual(amd["exit_price"], 96.0)

        msft = client.storage["trades"][2]
        self.assertEqual(msft["status"], "OPEN")
        self.assertEqual(msft["entry_price"], 100.5)  # promedio de 100.0 y 101.0
        self.assertEqual(msft["stop_loss"], 97.0)     # max(101 - 2*2, 95) = 97.0
        self.assertEqual(msft["strategy_props"]["units"], 2)
        self.assertEqual(msft["strategy_props"]["unit_fills"], [100.0, 101.0])
        self.assertEqual(msft["strategy_props"]["trailing_stop"], 95.0)
        self.assertEqual(msft["strategy_props"]["next_pyramid_price"], 102.0)

        short_hist = client.storage["trades"][3]
        self.assertEqual(short_hist["status"], "CLOSED")
        self.assertEqual(short_hist["exit_reason"], "TRAILING_STOP")
        self.assertEqual(short_hist["exit_price"], 102.0)

    def test_append_new_trades_portfolio_heat_limit_5(self):
        open_4 = [
            {"id": i + 1, "ticker": f"OPEN{i}", "strategy": "turtle", "status": "OPEN", "taken": False, "entry_date": "2025-10-01"}
            for i in range(4)
        ]
        client = FakeSupabaseClient({"trades": open_4})

        candidates = [
            {"ticker": "C1", "close_price": 50.0, "score": 3.0, "target": None, "stop_loss": 46.0, "strategy_props": {"n_value": 2.0, "donchian_exit_low": 47.0, "donchian_entry_high": 49.5}},
            {"ticker": "C2", "close_price": 60.0, "score": 5.5, "target": None, "stop_loss": 54.0, "strategy_props": {"n_value": 3.0, "donchian_exit_low": 55.0, "donchian_entry_high": 59.0}},
            {"ticker": "C3", "close_price": 70.0, "score": 4.0, "target": None, "stop_loss": 64.0, "strategy_props": {"n_value": 3.0, "donchian_exit_low": 65.0, "donchian_entry_high": 69.0}},
            {"ticker": "C4", "close_price": 80.0, "score": 2.0, "target": None, "stop_loss": 74.0, "strategy_props": {"n_value": 3.0, "donchian_exit_low": 75.0, "donchian_entry_high": 79.0}},
            {"ticker": "C5", "close_price": 90.0, "score": 1.0, "target": None, "stop_loss": 84.0, "strategy_props": {"n_value": 3.0, "donchian_exit_low": 85.0, "donchian_entry_high": 89.0}},
        ]

        inserted = data_loader.append_new_trades(candidates, "2026-11-17", strategy="turtle", supabase_client=client)
        self.assertEqual(len(inserted), 1)
        self.assertEqual(inserted[0]["ticker"], "C2")
        self.assertIsNone(inserted[0]["target"])
        c2_props = inserted[0]["strategy_props"]
        self.assertEqual(c2_props["units"], 1)
        self.assertEqual(c2_props["trailing_stop"], 55.0)
        self.assertEqual(c2_props["donchian_entry_high_at_entry"], 59.0)
        self.assertEqual(c2_props["turtle_system"], "S2")
        self.assertNotIn("trailing_stop_10d", c2_props)
        self.assertNotIn("donchian_high_20_entry", c2_props)

        # Con 5 abiertas, no debe abrir ninguna más
        inserted_full = data_loader.append_new_trades(candidates, "2026-11-17", strategy="turtle", supabase_client=client)
        self.assertEqual(len(inserted_full), 0)

    def test_persist_screener_candidates_and_normalize_kotegawa(self):
        client = FakeSupabaseClient()
        kote_raw = [{
            "Ticker": "AAPL",
            "Price": 200.0,
            "Bounce_Score": 88.5,
            "Target_FrontRun": 204.25,
            "Stop_Loss_Sugerido": 195.0,
            "RSI": 29.5,
            "Z-Score": -2.4,
            "ATR_14": 3.33,
        }]
        norm_kote = data_loader.normalize_kotegawa_candidates(kote_raw)
        saved_kote = data_loader.persist_screener_candidates(norm_kote, "2026-11-17", strategy="kotegawa", supabase_client=client)
        self.assertEqual(len(saved_kote), 1)
        self.assertEqual(saved_kote[0]["strategy"], "kotegawa")
        self.assertEqual(saved_kote[0]["target"], 204.25)

        turtle_cands = [{
            "ticker": "NVDA",
            "close_price": 140.0,
            "score": 4.25,
            "target": None,
            "stop_loss": 128.1,
            "strategy_props": {"n_value": 5.95, "atr_pct": 4.25},
        }]
        saved_turtle = data_loader.persist_screener_candidates(turtle_cands, "2026-11-17", strategy="turtle", supabase_client=client)
        self.assertEqual(len(saved_turtle), 1)
        self.assertEqual(saved_turtle[0]["strategy"], "turtle")
        self.assertIsNone(saved_turtle[0]["target"])

    def test_calculate_rsi_zero_loss_returns_100(self):
        # Serie estrictamente creciente -> avg_loss == 0 y avg_gain > 0 -> RSI debe ser 100.0 (no NaN)
        rising = pd.Series([100.0 + i for i in range(25)], dtype=float)
        rsi = calculate_rsi(rising, periods=14)
        self.assertFalse(pd.isna(rsi.iloc[-1]))
        self.assertEqual(float(rsi.iloc[-1]), 100.0)

    def test_get_ticker_fundamentals_include_calendar_false_skips_calendar(self):
        class FakeTicker:
            def __init__(self):
                self.info_accessed = False
                self.calendar_accessed = False

            @property
            def info(self):
                self.info_accessed = True
                return {"trailingPE": 20.0}

            @property
            def calendar(self):
                self.calendar_accessed = True
                raise AssertionError("No debe consultarse calendar cuando include_calendar=False")

            def get_earnings_dates(self, limit=1):
                self.calendar_accessed = True
                raise AssertionError("No debe consultarse get_earnings_dates cuando include_calendar=False")

        fake = FakeTicker()
        with patch.object(data_loader.yf, "Ticker", return_value=fake):
            res = data_loader.get_ticker_fundamentals("AAPL", include_calendar=False)

        self.assertTrue(fake.info_accessed)
        self.assertFalse(fake.calendar_accessed)
        self.assertEqual(res["info"], {"trailingPE": 20.0})
        self.assertIsNone(res["next_earnings_date"])

    def _make_garp_history_df(self, periods, base_close, close_prev, close_today, low_today, high_today):
        dates = pd.date_range("2025-01-01", periods=periods, freq="B")
        closes = np.full(periods, base_close, dtype=float)
        lows = closes - 1.0
        highs = closes + 1.0
        if periods >= 2:
            closes[-2] = close_prev
            lows[-2] = close_prev - 1.0
            highs[-2] = close_prev + 1.0
        closes[-1] = close_today
        lows[-1] = low_today
        highs[-1] = high_today
        return pd.DataFrame({"High": highs, "Low": lows, "Close": closes}, index=dates)

    def test_evaluate_open_trades_garp_lifecycle(self):
        client = FakeSupabaseClient({
            "trades": [
                # 1. Cierre por SL inicial (-12%): low_today <= active_stop (88.0), incluso con high_today alto (anti look-ahead)
                {
                    "id": 10,
                    "ticker": "GARP_SL",
                    "strategy": "garp",
                    "taken": False,
                    "status": "OPEN",
                    "entry_date": "2025-10-01",
                    "entry_price": 100.0,
                    "target": None,
                    "stop_loss": 88.0,
                    "strategy_props": {
                        "initial_stop": 88.0,
                        "active_stop": 88.0,
                        "highest_high": 102.0,
                        "trailing_activated": False,
                        "trailing_activation_pct": 15.0,
                        "trailing_distance_pct": 10.0,
                        "consecutive_below_sma200": 0,
                    },
                },
                # 2. Cierre por TRAILING_STOP: trailing_activated=True, low_today <= active_stop (108.0)
                {
                    "id": 11,
                    "ticker": "GARP_TRAIL",
                    "strategy": "garp",
                    "taken": False,
                    "status": "OPEN",
                    "entry_date": "2025-10-01",
                    "entry_price": 100.0,
                    "target": None,
                    "stop_loss": 108.0,
                    "strategy_props": {
                        "initial_stop": 88.0,
                        "active_stop": 108.0,
                        "highest_high": 120.0,
                        "trailing_activated": True,
                        "trailing_activation_pct": 15.0,
                        "trailing_distance_pct": 10.0,
                        "consecutive_below_sma200": 0,
                    },
                },
                # 3. Salida estructural: 2 cierres consecutivos < SMA_200 (base 100 -> SMA200 ~100, prev=95, today=94, low=93 > active_stop 88)
                {
                    "id": 12,
                    "ticker": "GARP_SMA200",
                    "strategy": "garp",
                    "taken": False,
                    "status": "OPEN",
                    "entry_date": "2025-10-01",
                    "entry_price": 100.0,
                    "target": None,
                    "stop_loss": 88.0,
                    "strategy_props": {
                        "initial_stop": 88.0,
                        "active_stop": 88.0,
                        "highest_high": 105.0,
                        "trailing_activated": False,
                        "trailing_activation_pct": 15.0,
                        "trailing_distance_pct": 10.0,
                        "consecutive_below_sma200": 1,
                    },
                },
                # 4. Sobrevive y activa trailing (+15%): high_today=120 -> trailing_activated=True, active_stop=108.0
                {
                    "id": 13,
                    "ticker": "GARP_RATCHET",
                    "strategy": "garp",
                    "taken": False,
                    "status": "OPEN",
                    "entry_date": "2025-10-01",
                    "entry_price": 100.0,
                    "target": None,
                    "stop_loss": 88.0,
                    "strategy_props": {
                        "initial_stop": 88.0,
                        "active_stop": 88.0,
                        "highest_high": 110.0,
                        "trailing_activated": False,
                        "trailing_activation_pct": 15.0,
                        "trailing_distance_pct": 10.0,
                        "consecutive_below_sma200": 0,
                    },
                },
                # 5. Historia insuficiente (< 201 velas): omite check SMA200 pero actualiza highest_high sin fallar
                {
                    "id": 14,
                    "ticker": "GARP_SHORT",
                    "strategy": "garp",
                    "taken": False,
                    "status": "OPEN",
                    "entry_date": "2025-10-01",
                    "entry_price": 100.0,
                    "target": None,
                    "stop_loss": 88.0,
                    "strategy_props": {
                        "initial_stop": 88.0,
                        "active_stop": 88.0,
                        "highest_high": 101.0,
                        "trailing_activated": False,
                        "trailing_activation_pct": 15.0,
                        "trailing_distance_pct": 10.0,
                        "consecutive_below_sma200": 0,
                    },
                },
            ]
        })

        histories = {
            "GARP_SL": self._make_garp_history_df(210, 100.0, 100.0, 95.0, low_today=87.5, high_today=118.0),
            "GARP_TRAIL": self._make_garp_history_df(210, 100.0, 115.0, 110.0, low_today=107.0, high_today=116.0),
            "GARP_SMA200": self._make_garp_history_df(210, 100.0, 95.0, 94.25, low_today=93.0, high_today=96.0),
            "GARP_RATCHET": self._make_garp_history_df(210, 100.0, 112.0, 118.0, low_today=110.0, high_today=120.0),
            "GARP_SHORT": self._make_garp_history_df(50, 100.0, 95.0, 94.0, low_today=93.0, high_today=108.0),
        }
        ticker_mocks = {}

        def fake_ticker(sym):
            m = MagicMock()
            m.history.return_value = histories[sym]
            ticker_mocks[sym] = m
            return m

        with patch.object(data_loader.yf, "Ticker", side_effect=fake_ticker):
            closed = data_loader.evaluate_open_trades(client)

        for sym, m in ticker_mocks.items():
            m.history.assert_called_once_with(period="1y")

        self.assertEqual(len(closed), 3)

        g_sl = client.storage["trades"][0]
        self.assertEqual(g_sl["status"], "CLOSED")
        self.assertEqual(g_sl["exit_reason"], "SL")
        self.assertEqual(g_sl["exit_price"], 88.0)

        g_trail = client.storage["trades"][1]
        self.assertEqual(g_trail["status"], "CLOSED")
        self.assertEqual(g_trail["exit_reason"], "TRAILING_STOP")
        self.assertEqual(g_trail["exit_price"], 108.0)

        g_sma = client.storage["trades"][2]
        self.assertEqual(g_sma["status"], "CLOSED")
        self.assertEqual(g_sma["exit_reason"], "SL")
        self.assertEqual(g_sma["exit_price"], 94.25)
        self.assertEqual(g_sma["strategy_props"]["consecutive_below_sma200"], 2)
        self.assertEqual(g_sma["strategy_props"]["exit_trigger"], "sma200_break")

        g_ratchet = client.storage["trades"][3]
        self.assertEqual(g_ratchet["status"], "OPEN")
        self.assertEqual(g_ratchet["stop_loss"], 108.0)
        self.assertEqual(g_ratchet["strategy_props"]["highest_high"], 120.0)
        self.assertTrue(g_ratchet["strategy_props"]["trailing_activated"])
        self.assertEqual(g_ratchet["strategy_props"]["active_stop"], 108.0)
        self.assertEqual(g_ratchet["strategy_props"]["consecutive_below_sma200"], 0)

        g_short = client.storage["trades"][4]
        self.assertEqual(g_short["status"], "OPEN")
        self.assertEqual(g_short["strategy_props"]["highest_high"], 108.0)
        self.assertFalse(g_short["strategy_props"]["trailing_activated"])

    def test_append_new_trades_garp_portfolio_heat_and_props(self):
        # 5 turtle OPEN (no deben afectar a garp) + 4 garp OPEN -> 1 slot libre para garp
        initial_trades = [
            {"id": i + 1, "ticker": f"T_OPEN{i}", "strategy": "turtle", "status": "OPEN", "taken": False, "entry_date": "2025-10-01"}
            for i in range(5)
        ] + [
            {"id": 10 + i, "ticker": f"G_OPEN{i}", "strategy": "garp", "status": "OPEN", "taken": False, "entry_date": "2025-10-01"}
            for i in range(4)
        ]
        client = FakeSupabaseClient({"trades": initial_trades})

        candidates = [
            {
                "ticker": "LOW_SCORE",
                "close_price": 100.0,
                "score": 55.0,
                "target": None,
                "stop_loss": 88.0,
                "strategy_props": {
                    "sma_200": 90.0,
                    "pe_ratio": 25.0,
                    "pe_source": "trailing",
                    "roe_pct": 18.0,
                    "debt_to_equity": 0.8,
                    "revenue_growth_pct": 10.0,
                    "trailing_activation_pct": 15.0,
                    "trailing_distance_pct": 10.0,
                },
            },
            {
                "ticker": "TOP_GARP",
                "close_price": 200.0,
                "score": 82.5,
                "target": None,
                "stop_loss": 176.0,
                "strategy_props": {
                    "sma_200": 180.0,
                    "pe_ratio": 16.5,
                    "pe_source": "forward",
                    "roe_pct": 28.0,
                    "debt_to_equity": 0.45,
                    "revenue_growth_pct": 18.5,
                    "trailing_activation_pct": 15.0,
                    "trailing_distance_pct": 10.0,
                },
            },
        ]

        inserted = data_loader.append_new_trades(candidates, "2026-12-03", strategy="garp", supabase_client=client)
        self.assertEqual(len(inserted), 1)
        trade = inserted[0]
        self.assertEqual(trade["ticker"], "TOP_GARP")
        self.assertEqual(trade["strategy"], "garp")
        self.assertIsNone(trade["target"])
        self.assertEqual(trade["stop_loss"], 176.0)

        props = trade["strategy_props"]
        self.assertEqual(props["initial_stop"], 176.0)
        self.assertEqual(props["active_stop"], 176.0)
        self.assertEqual(props["highest_high"], 200.0)
        self.assertFalse(props["trailing_activated"])
        self.assertEqual(props["trailing_activation_price"], 230.0)
        self.assertEqual(props["trailing_activation_pct"], 15.0)
        self.assertEqual(props["trailing_distance_pct"], 10.0)
        self.assertEqual(props["consecutive_below_sma200"], 0)
        self.assertEqual(props["sma_200_at_entry"], 180.0)
        self.assertEqual(props["pe_ratio"], 16.5)
        self.assertEqual(props["pe_source"], "forward")
        self.assertEqual(props["roe_pct"], 28.0)
        self.assertEqual(props["debt_to_equity"], 0.45)
        self.assertEqual(props["revenue_growth_pct"], 18.5)

        # Con 5 abiertas de garp, no debe abrir ninguna más
        inserted_full = data_loader.append_new_trades(candidates, "2026-12-03", strategy="garp", supabase_client=client)
        self.assertEqual(len(inserted_full), 0)

    def test_persist_screener_candidates_garp_and_enabled_strategies(self):
        self.assertIn("garp", data_loader.ENABLED_STRATEGIES)
        client = FakeSupabaseClient()
        garp_cands = [{
            "ticker": "MSFT",
            "close_price": 400.0,
            "score": 76.4,
            "target": None,
            "stop_loss": 352.0,
            "strategy_props": {"pe_ratio": 24.0, "pe_source": "trailing", "roe_pct": 35.0},
        }]
        saved = data_loader.persist_screener_candidates(garp_cands, "2026-12-03", strategy="garp", supabase_client=client)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["strategy"], "garp")
        self.assertIsNone(saved[0]["target"])

        # Reejecución el mismo día no debe duplicar
        saved_dup = data_loader.persist_screener_candidates(garp_cands, "2026-12-03", strategy="garp", supabase_client=client)
        self.assertEqual(len(saved_dup), 0)


def _make_garp_batch_df(ticker_specs):
    """
    Construye un DataFrame MultiIndex (Ticker, Field) para probar GARP + Pullback.
    Por defecto crea una tendencia alcista (100 -> 150) seguida de un pullback en los últimos
    10 días hacia la SMA_50 (~144), terminando con vela verde (Close > Open) y RSI <= 48.
    """
    dates = pd.date_range("2025-01-01", periods=220, freq="B")
    frames = {}
    for ticker, spec in ticker_specs.items():
        n_rows = spec.get("rows", 220)
        closes = np.linspace(100.0, 155.0, n_rows)
        if spec.get("pullback", True) and n_rows >= 20:
            # Pullback en las últimas 10 ruedas para llevar RSI <= 48 y Low <= SMA_50 * 1.02
            closes[-10:-1] = np.linspace(153.0, 138.0, 9)
            closes[-1] = spec.get("last_close", 139.5)
        elif "last_close" in spec:
            closes[-1] = spec["last_close"]

        opens = closes - 0.5
        highs = closes + 1.0
        lows = closes - 1.0

        if "last_open" in spec:
            opens[-1] = spec["last_open"]
        else:
            opens[-1] = closes[-1] - 1.0  # vela verde por defecto

        if "last_low" in spec:
            lows[-1] = spec["last_low"]

        cols = {
            "Open": opens,
            "High": highs,
            "Low": lows,
            "Close": closes,
            "Volume": np.full(n_rows, 2_000_000.0),
        }
        if spec.get("drop_open"):
            del cols["Open"]

        frames[ticker] = pd.DataFrame(cols, index=dates[-n_rows:])

    return pd.concat(frames, axis=1, sort=True)


class TestGarpEngine(unittest.TestCase):
    def test_stage1_technical_filters_and_missing_open(self):
        # 1. Falta columna Open -> retorna [] sin excepción
        df_no_open = _make_garp_batch_df({"NOOPEN": {"drop_open": True}})
        self.assertEqual(run_garp_strategy(df_no_open, fundamentals_fetcher=lambda _t: {}), [])

        # 2. Filtros técnicos: válido vs corto (<200) vs vela roja vs sin pullback (Low lejos de SMA50)
        specs = {
            "VALID": {},
            "SHORT": {"rows": 150},
            "RED": {"last_open": 141.0, "last_close": 139.5},
            "NOPULL": {"pullback": False, "last_low": 154.0, "last_close": 155.0, "last_open": 154.5},
        }
        df_raw = _make_garp_batch_df(specs)
        fetched_tickers = []

        def fake_fetcher(sym):
            fetched_tickers.append(sym)
            return {
                "info": {
                    "trailingPE": 20.0,
                    "returnOnEquity": 0.25,
                    "debtToEquity": 45.0,
                    "revenueGrowth": 0.14,
                }
            }

        results = run_garp_strategy(df_raw, fundamentals_fetcher=fake_fetcher)
        # Solo VALID debe pasar Etapa 1 y consultar fundamentales
        self.assertEqual(fetched_tickers, ["VALID"])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["ticker"], "VALID")

    def test_stage2_fundamentals_normalization_pe_fallback_and_strict_none(self):
        specs = {
            "TRAILING_OK": {},
            "FORWARD_FALLBACK": {},
            "NEG_TRAILING_NO_FALLBACK": {},
            "MISSING_ROE": {},
            "HIGH_DE": {},
            "NEG_DE": {},
            "FETCH_ERR": {},
        }
        df_raw = _make_garp_batch_df(specs)

        fundamentals_map = {
            "TRAILING_OK": {
                "info": {
                    "trailingPE": 22.4,
                    "forwardPE": 15.0,
                    "returnOnEquity": 0.245,   # 24.5%
                    "debtToEquity": 150.0,     # 1.50 (en el límite exacto)
                    "revenueGrowth": 0.142,    # 14.2%
                }
            },
            "FORWARD_FALLBACK": {
                "info": {
                    "trailingPE": None,
                    "forwardPE": 18.0,
                    "returnOnEquity": 0.20,
                    "debtToEquity": 50.0,
                    "revenueGrowth": 0.10,
                }
            },
            # trailingPE <= 0 NO debe caer a forwardPE
            "NEG_TRAILING_NO_FALLBACK": {
                "info": {
                    "trailingPE": -5.0,
                    "forwardPE": 18.0,
                    "returnOnEquity": 0.25,
                    "debtToEquity": 40.0,
                    "revenueGrowth": 0.15,
                }
            },
            "MISSING_ROE": {
                "info": {
                    "trailingPE": 20.0,
                    "returnOnEquity": None,
                    "debtToEquity": 40.0,
                    "revenueGrowth": 0.15,
                }
            },
            "HIGH_DE": {
                "info": {
                    "trailingPE": 20.0,
                    "returnOnEquity": 0.25,
                    "debtToEquity": 151.0,  # 1.51 > 1.50
                    "revenueGrowth": 0.15,
                }
            },
            "NEG_DE": {
                "info": {
                    "trailingPE": 20.0,
                    "returnOnEquity": 0.25,
                    "debtToEquity": -10.0,
                    "revenueGrowth": 0.15,
                }
            },
        }

        def fake_fetcher(sym):
            if sym == "FETCH_ERR":
                raise RuntimeError("Yahoo Finance timeout")
            return fundamentals_map[sym]

        results = run_garp_strategy(df_raw, fundamentals_fetcher=fake_fetcher)
        by_ticker = {r["ticker"]: r for r in results}

        self.assertEqual(set(by_ticker.keys()), {"TRAILING_OK", "FORWARD_FALLBACK"})

        t_props = by_ticker["TRAILING_OK"]["strategy_props"]
        self.assertEqual(t_props["pe_ratio"], 22.4)
        self.assertEqual(t_props["pe_source"], "trailing")
        self.assertEqual(t_props["roe_pct"], 24.5)
        self.assertEqual(t_props["debt_to_equity"], 1.5)
        self.assertEqual(t_props["revenue_growth_pct"], 14.2)

        f_props = by_ticker["FORWARD_FALLBACK"]["strategy_props"]
        self.assertEqual(f_props["pe_ratio"], 18.0)
        self.assertEqual(f_props["pe_source"], "forward")

    def test_composite_score_top5_ranking_and_contract(self):
        # 6 tickers válidos con distintos P/E, ROE y Growth para verificar ranking Top 5
        specs = {f"G{i}": {} for i in range(1, 7)}
        df_raw = _make_garp_batch_df(specs)

        # G6 mejor (PE bajo, ROE alto, Growth alto) -> G1 peor
        pe_by_ticker = {"G1": 29.0, "G2": 25.0, "G3": 20.0, "G4": 15.0, "G5": 12.0, "G6": 8.0}
        roe_by_ticker = {"G1": 0.15, "G2": 0.20, "G3": 0.25, "G4": 0.30, "G5": 0.35, "G6": 0.45}
        rev_by_ticker = {"G1": 0.08, "G2": 0.12, "G3": 0.16, "G4": 0.20, "G5": 0.25, "G6": 0.35}

        def fake_fetcher(sym):
            return {
                "info": {
                    "trailingPE": pe_by_ticker[sym],
                    "returnOnEquity": roe_by_ticker[sym],
                    "debtToEquity": 40.0,
                    "revenueGrowth": rev_by_ticker[sym],
                }
            }

        results = run_garp_strategy(df_raw, fundamentals_fetcher=fake_fetcher)
        self.assertEqual(len(results), 5)
        self.assertEqual([r["ticker"] for r in results], ["G6", "G5", "G4", "G3", "G2"])

        top = results[0]
        self.assertIsNone(top["target"])
        self.assertEqual(top["stop_loss"], round(top["close_price"] * 0.88, 2))
        self.assertGreater(top["score"], results[-1]["score"])
        self.assertLessEqual(top["score"], 100.0)

        props = top["strategy_props"]
        expected_keys = {
            "sma_50",
            "sma_200",
            "rsi_14",
            "pe_ratio",
            "pe_source",
            "roe_pct",
            "debt_to_equity",
            "revenue_growth_pct",
            "initial_stop_pct",
            "trailing_activation_pct",
            "trailing_distance_pct",
        }
        self.assertEqual(set(props.keys()), expected_keys)
        self.assertEqual(props["initial_stop_pct"], 12.0)
        self.assertEqual(props["trailing_activation_pct"], 15.0)
        self.assertEqual(props["trailing_distance_pct"], 10.0)

        # Verificación directa de la fórmula calculate_garp_score
        # PE=15 -> 15 pts; ROE=40% -> 25 pts; Rev=30% -> 25 pts; RSI=30 -> 20 pts => 85.0
        self.assertEqual(calculate_garp_score(15.0, 40.0, 30.0, 30.0), 85.0)


if __name__ == "__main__":
    unittest.main()
