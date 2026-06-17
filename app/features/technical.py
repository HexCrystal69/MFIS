"""Technical indicator feature computation.

Computes technical analysis indicators from historical price data using
the `ta` library and pandas. All indicators are computed with configurable
window parameters.
"""

import logging
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import ta

logger = logging.getLogger(__name__)


def compute_technical_indicators(
    prices_df: pd.DataFrame,
    include_all: bool = True,
) -> pd.DataFrame:
    """Compute a comprehensive set of technical indicators.

    Args:
        prices_df: DataFrame with columns [date, open, high, low, close, volume].
                   Must be sorted by date ascending.
        include_all: If True, compute all available indicators.

    Returns:
        DataFrame with original price columns plus indicator columns.
    """
    if prices_df.empty or len(prices_df) < 2:
        logger.warning("Insufficient price data for technical indicators")
        return prices_df

    df = prices_df.copy()
    df = df.sort_values("date").reset_index(drop=True)

    close = df["close"]
    high = df["high"]
    low = df["low"]
    volume = df["volume"].astype(float)

    # ---- Moving Averages ----
    for window in [20, 50, 200]:
        if len(df) >= window:
            df[f"sma_{window}"] = ta.trend.sma_indicator(close, window=window)
        else:
            df[f"sma_{window}"] = np.nan

    for window in [12, 26]:
        if len(df) >= window:
            df[f"ema_{window}"] = ta.trend.ema_indicator(close, window=window)
        else:
            df[f"ema_{window}"] = np.nan

    # ---- RSI (Relative Strength Index) ----
    if len(df) >= 14:
        df["rsi_14"] = ta.momentum.rsi(close, window=14)
    else:
        df["rsi_14"] = np.nan

    # ---- MACD (Moving Average Convergence Divergence) ----
    if len(df) >= 26:
        macd = ta.trend.MACD(close, window_slow=26, window_fast=12, window_sign=9)
        df["macd"] = macd.macd()
        df["macd_signal"] = macd.macd_signal()
        df["macd_histogram"] = macd.macd_diff()
    else:
        df["macd"] = np.nan
        df["macd_signal"] = np.nan
        df["macd_histogram"] = np.nan

    # ---- Bollinger Bands ----
    if len(df) >= 20:
        bb = ta.volatility.BollingerBands(close, window=20, window_dev=2)
        df["bb_upper"] = bb.bollinger_hband()
        df["bb_middle"] = bb.bollinger_mavg()
        df["bb_lower"] = bb.bollinger_lband()
        df["bb_width"] = bb.bollinger_wband()
        df["bb_pct"] = bb.bollinger_pband()
    else:
        for col in ["bb_upper", "bb_middle", "bb_lower", "bb_width", "bb_pct"]:
            df[col] = np.nan

    # ---- Stochastic Oscillator ----
    if len(df) >= 14:
        stoch = ta.momentum.StochasticOscillator(high, low, close, window=14, smooth_window=3)
        df["stoch_k"] = stoch.stoch()
        df["stoch_d"] = stoch.stoch_signal()
    else:
        df["stoch_k"] = np.nan
        df["stoch_d"] = np.nan

    # ---- VWAP (Volume Weighted Average Price) ----
    if volume.sum() > 0:
        cumulative_volume = volume.cumsum()
        cumulative_vp = (close * volume).cumsum()
        df["vwap"] = cumulative_vp / cumulative_volume.replace(0, np.nan)
    else:
        df["vwap"] = np.nan

    # ---- Average Directional Index (ADX) ----
    if len(df) >= 14:
        adx = ta.trend.ADXIndicator(high, low, close, window=14)
        df["adx"] = adx.adx()
        df["adx_pos"] = adx.adx_pos()
        df["adx_neg"] = adx.adx_neg()
    else:
        df["adx"] = np.nan
        df["adx_pos"] = np.nan
        df["adx_neg"] = np.nan

    # ---- On-Balance Volume (OBV) ----
    df["obv"] = ta.volume.on_balance_volume(close, volume)

    # ---- Rate of Change (ROC) ----
    if len(df) >= 12:
        df["roc_12"] = ta.momentum.roc(close, window=12)
    else:
        df["roc_12"] = np.nan

    # ---- Williams %R ----
    if len(df) >= 14:
        df["williams_r"] = ta.momentum.williams_r(high, low, close, lbp=14)
    else:
        df["williams_r"] = np.nan

    # ---- Commodity Channel Index (CCI) ----
    if len(df) >= 20:
        df["cci_20"] = ta.trend.cci(high, low, close, window=20)
    else:
        df["cci_20"] = np.nan

    # ---- Price position relative to moving averages ----
    for window in [20, 50, 200]:
        sma_col = f"sma_{window}"
        if sma_col in df.columns:
            df[f"price_to_sma_{window}"] = close / df[sma_col].replace(0, np.nan)

    return df


def get_latest_technical_features(
    prices_df: pd.DataFrame,
) -> Dict[str, Optional[float]]:
    """Compute technical indicators and return only the latest values.

    Args:
        prices_df: DataFrame with OHLCV data sorted by date.

    Returns:
        Dict mapping indicator names to their latest values.
    """
    df = compute_technical_indicators(prices_df)

    if df.empty:
        return {}

    latest = df.iloc[-1]

    # Extract only indicator columns (exclude raw price data)
    indicator_cols = [
        col for col in df.columns
        if col not in ["date", "open", "high", "low", "close", "adj_close", "volume", "stock_id"]
    ]

    features = {}
    for col in indicator_cols:
        value = latest[col]
        if pd.isna(value):
            features[col] = None
        else:
            features[col] = float(value)

    return features
