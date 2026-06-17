"""Volatility feature computation.

Computes various volatility measures from historical price data including
realized volatility, Parkinson, Garman-Klass, ATR, and relative volume.
"""

import logging
from typing import Dict, Optional

import numpy as np
import pandas as pd
import ta

logger = logging.getLogger(__name__)

# Annualization factor (trading days per year)
TRADING_DAYS_PER_YEAR = 252


def compute_volatility_features(
    prices_df: pd.DataFrame,
) -> Dict[str, Optional[float]]:
    """Compute a comprehensive set of volatility features.

    Args:
        prices_df: DataFrame with columns [date, open, high, low, close, volume].
                   Must be sorted by date ascending.

    Returns:
        Dict mapping volatility feature names to their latest values.
    """
    if prices_df.empty or len(prices_df) < 5:
        logger.warning("Insufficient data for volatility features")
        return {}

    df = prices_df.copy().sort_values("date").reset_index(drop=True)

    close = df["close"]
    high = df["high"]
    low = df["low"]
    open_price = df["open"]
    volume = df["volume"].astype(float)

    features: Dict[str, Optional[float]] = {}

    # ---- Log Returns ----
    log_returns = np.log(close / close.shift(1)).dropna()

    # ---- Historical (Realized) Volatility ----
    for window in [20, 60, 252]:
        if len(log_returns) >= window:
            vol = log_returns.rolling(window=window).std() * np.sqrt(TRADING_DAYS_PER_YEAR)
            features[f"realized_vol_{window}d"] = _safe_float(vol.iloc[-1])
        else:
            features[f"realized_vol_{window}d"] = None

    # ---- Parkinson Volatility ----
    # Uses high-low range; more efficient estimator than close-to-close
    for window in [20, 60]:
        if len(df) >= window:
            hl_log = np.log(high / low) ** 2
            parkinson = np.sqrt(
                hl_log.rolling(window=window).mean() / (4 * np.log(2))
            ) * np.sqrt(TRADING_DAYS_PER_YEAR)
            features[f"parkinson_vol_{window}d"] = _safe_float(parkinson.iloc[-1])
        else:
            features[f"parkinson_vol_{window}d"] = None

    # ---- Garman-Klass Volatility ----
    # Incorporates open, high, low, close for better efficiency
    for window in [20, 60]:
        if len(df) >= window:
            hl_term = 0.5 * np.log(high / low) ** 2
            co_term = (2 * np.log(2) - 1) * np.log(close / open_price) ** 2
            gk = hl_term - co_term
            gk_vol = np.sqrt(
                gk.rolling(window=window).mean() * TRADING_DAYS_PER_YEAR
            )
            features[f"garman_klass_vol_{window}d"] = _safe_float(gk_vol.iloc[-1])
        else:
            features[f"garman_klass_vol_{window}d"] = None

    # ---- ATR (Average True Range) ----
    if len(df) >= 14:
        atr_indicator = ta.volatility.AverageTrueRange(high, low, close, window=14)
        atr_value = atr_indicator.average_true_range()
        features["atr_14"] = _safe_float(atr_value.iloc[-1])

        # ATR as percentage of close price
        atr_pct = (atr_value / close) * 100
        features["atr_14_pct"] = _safe_float(atr_pct.iloc[-1])
    else:
        features["atr_14"] = None
        features["atr_14_pct"] = None

    # ---- Relative Volume ----
    # Current volume vs 20-day average
    if len(df) >= 20:
        avg_vol_20 = volume.rolling(window=20).mean()
        rel_vol = volume / avg_vol_20.replace(0, np.nan)
        features["relative_volume_20d"] = _safe_float(rel_vol.iloc[-1])
    else:
        features["relative_volume_20d"] = None

    # ---- Volatility Ratio ----
    # Short-term vol / long-term vol (indicates volatility regime change)
    vol_20 = features.get("realized_vol_20d")
    vol_60 = features.get("realized_vol_60d")
    if vol_20 is not None and vol_60 is not None and vol_60 > 0:
        features["vol_ratio_20_60"] = round(vol_20 / vol_60, 4)
    else:
        features["vol_ratio_20_60"] = None

    # ---- Maximum Drawdown (20d, 60d) ----
    for window in [20, 60]:
        if len(df) >= window:
            window_close = close.tail(window)
            rolling_max = window_close.cummax()
            drawdown = (window_close - rolling_max) / rolling_max
            features[f"max_drawdown_{window}d"] = _safe_float(drawdown.min())
        else:
            features[f"max_drawdown_{window}d"] = None

    # ---- Close-to-Close Return Statistics ----
    if len(log_returns) >= 20:
        recent_returns = log_returns.tail(20)
        features["return_skewness_20d"] = _safe_float(recent_returns.skew())
        features["return_kurtosis_20d"] = _safe_float(recent_returns.kurtosis())
    else:
        features["return_skewness_20d"] = None
        features["return_kurtosis_20d"] = None

    return features


def _safe_float(value) -> Optional[float]:
    """Safely convert a value to float, returning None for NaN/Inf."""
    if value is None:
        return None
    try:
        f = float(value)
        if np.isnan(f) or np.isinf(f):
            return None
        return round(f, 6)
    except (ValueError, TypeError):
        return None
