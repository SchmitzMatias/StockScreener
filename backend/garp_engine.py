import logging
import math
from typing import Any, Callable, Dict, List, Optional

import pandas as pd

import data_loader
from technical_analysis import calculate_rsi

logger = logging.getLogger(__name__)

INITIAL_STOP_PCT = 12.0
TRAILING_ACTIVATION_PCT = 15.0
TRAILING_DISTANCE_PCT = 10.0

MAX_PE = 30.0
MIN_ROE_PCT = 15.0
MAX_DEBT_TO_EQUITY = 1.5
MIN_REVENUE_GROWTH_PCT = 8.0
MAX_RSI = 48.0
PULLBACK_SMA50_MULTIPLIER = 1.02


def _stack_batch_dataframe(df_raw: pd.DataFrame) -> pd.DataFrame:
    """Apila un DataFrame batch de yfinance en MultiIndex (Date, Ticker)."""
    if isinstance(df_raw.columns, pd.MultiIndex):
        try:
            df_stacked = df_raw.stack(level=0, future_stack=True)
        except TypeError:
            df_stacked = df_raw.stack(level=0)
    else:
        df_stacked = df_raw.copy()
        df_stacked["Ticker"] = "UNKNOWN"
        df_stacked = df_stacked.set_index("Ticker", append=True)

    if df_stacked.index.names[1] is None or df_stacked.index.names[1] != "Ticker":
        df_stacked.index.names = ["Date", "Ticker"]

    df_stacked = df_stacked.sort_index(level="Date")
    return df_stacked


def _to_finite_float(value: Any) -> Optional[float]:
    """Convierte un valor a float finito o retorna None si es inválido/faltante."""
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return num


def _extract_and_normalize_fundamentals(
    ticker: str, info: Optional[Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """
    Aplica política estricta sobre las 4 métricas fundamentales de yfinance,
    normalizando explícitamente unidades antes de evaluar umbrales:
      - P/E: trailingPE primario; fallback a forwardPE únicamente si trailingPE is None.
      - ROE: returnOnEquity (decimal) * 100 -> >= 15.0%
      - Debt/Equity: debtToEquity (base 100) / 100 -> 0.0 <= D/E <= 1.5
      - Revenue Growth YoY: revenueGrowth (decimal) * 100 -> >= 8.0%
    """
    if not isinstance(info, dict) or not info:
        logger.debug(f"[garp][{ticker}] Descartado: objeto info vacío o indisponible.")
        return None

    raw_trailing_pe = info.get("trailingPE")
    if raw_trailing_pe is not None:
        pe_ratio = _to_finite_float(raw_trailing_pe)
        pe_source = "trailing"
    else:
        pe_ratio = _to_finite_float(info.get("forwardPE"))
        pe_source = "forward"

    raw_roe = _to_finite_float(info.get("returnOnEquity"))
    raw_de = _to_finite_float(info.get("debtToEquity"))
    raw_rev_growth = _to_finite_float(info.get("revenueGrowth"))

    if pe_ratio is None or raw_roe is None or raw_de is None or raw_rev_growth is None:
        logger.debug(
            f"[garp][{ticker}] Descartado por métrica fundamental faltante "
            f"(pe={pe_ratio}, roe={raw_roe}, de={raw_de}, rev_growth={raw_rev_growth})."
        )
        return None

    roe_pct = raw_roe * 100.0
    debt_to_equity = raw_de / 100.0
    revenue_growth_pct = raw_rev_growth * 100.0

    if not (0.0 < pe_ratio <= MAX_PE):
        logger.debug(f"[garp][{ticker}] Descartado: P/E ({pe_ratio:.2f}, {pe_source}) fuera de (0, {MAX_PE}].")
        return None
    if roe_pct < MIN_ROE_PCT:
        logger.debug(f"[garp][{ticker}] Descartado: ROE ({roe_pct:.2f}%) < {MIN_ROE_PCT}%.")
        return None
    if not (0.0 <= debt_to_equity <= MAX_DEBT_TO_EQUITY):
        logger.debug(
            f"[garp][{ticker}] Descartado: Debt/Equity ({debt_to_equity:.2f}) fuera de [0, {MAX_DEBT_TO_EQUITY}]."
        )
        return None
    if revenue_growth_pct < MIN_REVENUE_GROWTH_PCT:
        logger.debug(
            f"[garp][{ticker}] Descartado: Revenue Growth ({revenue_growth_pct:.2f}%) < {MIN_REVENUE_GROWTH_PCT}%."
        )
        return None

    return {
        "pe_ratio": pe_ratio,
        "pe_source": pe_source,
        "roe_pct": roe_pct,
        "debt_to_equity": debt_to_equity,
        "revenue_growth_pct": revenue_growth_pct,
    }


def calculate_garp_score(
    pe_ratio: float, roe_pct: float, revenue_growth_pct: float, rsi_14: float
) -> float:
    """
    Score Compuesto GARP de 0 a 100:
      - 30% Valuación: max(0, (30 - P/E) / 30) * 30
      - 25% Calidad (ROE): min(ROE% / 40, 1.0) * 25
      - 25% Crecimiento (Rev Growth YoY): min(RevGrowth% / 30, 1.0) * 25
      - 20% Timing técnico (RSI): max(0, min(1, (48 - RSI) / 18)) * 20
    """
    val_score = max(0.0, (30.0 - pe_ratio) / 30.0) * 30.0
    roe_score = min(roe_pct / 40.0, 1.0) * 25.0
    growth_score = min(revenue_growth_pct / 30.0, 1.0) * 25.0
    rsi_score = max(0.0, min(1.0, (48.0 - rsi_14) / 18.0)) * 20.0
    total = min(100.0, max(0.0, val_score + roe_score + growth_score + rsi_score))
    return round(total, 2)


def run_garp_strategy(
    df_raw: pd.DataFrame,
    fundamentals_fetcher: Optional[Callable[[str], Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Motor híbrido GARP + Pullback sobre el DataFrame batch histórico del S&P 500.

    Etapa 1 (vectorizada):
      - Close > SMA_200 y SMA_50 > SMA_200
      - Low <= SMA_50 * 1.02 y RSI_14 <= 48
      - Vela verde (Close > Open)

    Etapa 2 (solo sobrevivientes técnicos):
      - Fundamentales estrictos via yfinance (.info) con normalización de unidades.
      - Ranking Top 5 por Score Compuesto (0-100) descendente.
    """
    if df_raw is None or df_raw.empty:
        logger.warning("[garp] DataFrame histórico vacío; no se evalúan candidatos.")
        return []

    df_stacked = _stack_batch_dataframe(df_raw)
    required_cols = {"Open", "High", "Low", "Close"}
    if not required_cols.issubset(set(df_stacked.columns)):
        logger.error("[garp] Faltan columnas OHLC requeridas en el DataFrame batch.")
        return []

    grouped = df_stacked.groupby(level="Ticker")
    df_stacked["SMA_50"] = grouped["Close"].transform(lambda x: x.rolling(50).mean())
    df_stacked["SMA_200"] = grouped["Close"].transform(lambda x: x.rolling(200).mean())
    df_stacked["RSI_14"] = grouped["Close"].transform(lambda x: calculate_rsi(x, periods=14))

    last_day_df = df_stacked.reset_index().groupby("Ticker").last()

    valid_df = last_day_df.dropna(
        subset=["Open", "High", "Low", "Close", "SMA_50", "SMA_200", "RSI_14"]
    )
    if valid_df.empty:
        logger.info("[garp] Ningún ticker cuenta con historia válida suficiente (>= 200 ruedas).")
        return []

    tech_survivors = valid_df[
        (valid_df["Close"] > valid_df["SMA_200"])
        & (valid_df["SMA_50"] > valid_df["SMA_200"])
        & (valid_df["Low"] <= valid_df["SMA_50"] * PULLBACK_SMA50_MULTIPLIER)
        & (valid_df["RSI_14"] <= MAX_RSI)
        & (valid_df["Close"] > valid_df["Open"])
    ]

    if tech_survivors.empty:
        logger.info("[garp] Ningún ticker superó la Etapa 1 técnica.")
        return []

    logger.info(
        f"[garp] {len(tech_survivors)} sobrevivientes técnicos. Evaluando fundamentales..."
    )

    fetcher = fundamentals_fetcher or (
        lambda sym: data_loader.get_ticker_fundamentals(sym, include_calendar=False)
    )

    candidates: List[Dict[str, Any]] = []
    for ticker, row in tech_survivors.iterrows():
        ticker_str = str(ticker)
        try:
            fundamentals = fetcher(ticker_str) or {}
            info = fundamentals.get("info")
        except Exception as e:
            logger.warning(f"[garp][{ticker_str}] Error consultando fundamentales: {e}")
            continue

        norm = _extract_and_normalize_fundamentals(ticker_str, info)
        if norm is None:
            continue

        close_raw = float(row["Close"])
        close_val = round(close_raw, 2)
        stop_loss = round(close_raw * (1.0 - (INITIAL_STOP_PCT / 100.0)), 2)
        rsi_val = float(row["RSI_14"])
        score = calculate_garp_score(
            pe_ratio=norm["pe_ratio"],
            roe_pct=norm["roe_pct"],
            revenue_growth_pct=norm["revenue_growth_pct"],
            rsi_14=rsi_val,
        )

        candidates.append(
            {
                "ticker": ticker_str,
                "close_price": close_val,
                "score": score,
                "target": None,
                "stop_loss": stop_loss,
                "strategy_props": {
                    "sma_50": round(float(row["SMA_50"]), 2),
                    "sma_200": round(float(row["SMA_200"]), 2),
                    "rsi_14": round(rsi_val, 2),
                    "pe_ratio": round(norm["pe_ratio"], 2),
                    "pe_source": norm["pe_source"],
                    "roe_pct": round(norm["roe_pct"], 2),
                    "debt_to_equity": round(norm["debt_to_equity"], 2),
                    "revenue_growth_pct": round(norm["revenue_growth_pct"], 2),
                    "initial_stop_pct": INITIAL_STOP_PCT,
                    "trailing_activation_pct": TRAILING_ACTIVATION_PCT,
                    "trailing_distance_pct": TRAILING_DISTANCE_PCT,
                },
            }
        )

    candidates_sorted = sorted(candidates, key=lambda c: c["score"], reverse=True)
    top5 = candidates_sorted[:5]
    logger.info(
        f"[garp] {len(candidates_sorted)} tickers superaron ambos filtros; Top {len(top5)} seleccionado."
    )
    return top5
