"""Evaluation Framework for AI Models.

Implements standard metrics for evaluating:
- Sentiment/Classification: F1, Accuracy
- Forecasting: RMSE, MAPE
- Strategy: Sharpe Ratio
"""

import numpy as np
from sklearn.metrics import accuracy_score, f1_score, mean_squared_error

def evaluate_classification(y_true, y_pred) -> dict:
    """Evaluate classification models (e.g., Sentiment, Event Detection)."""
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "f1_weighted": float(f1_score(y_true, y_pred, average="weighted"))
    }

def mean_absolute_percentage_error(y_true, y_pred) -> float:
    """Calculate MAPE, handling zero values."""
    y_true, y_pred = np.array(y_true), np.array(y_pred)
    # Avoid division by zero
    non_zero = y_true != 0
    if not np.any(non_zero):
        return 0.0
    return float(np.mean(np.abs((y_true[non_zero] - y_pred[non_zero]) / y_true[non_zero])) * 100)

def evaluate_forecasting(y_true, y_pred) -> dict:
    """Evaluate time series forecasting models."""
    rmse = np.sqrt(mean_squared_error(y_true, y_pred))
    mape = mean_absolute_percentage_error(y_true, y_pred)
    
    return {
        "rmse": float(rmse),
        "mape": float(mape)
    }

def calculate_sharpe_ratio(returns, risk_free_rate: float = 0.02, periods_per_year: int = 252) -> float:
    """Calculate annualized Sharpe Ratio.
    
    Args:
        returns: Array or list of periodic returns (e.g., daily).
        risk_free_rate: Annual risk-free rate (e.g., 2%).
        periods_per_year: Number of periods in a year (252 for daily).
    """
    returns_arr = np.array(returns)
    if len(returns_arr) < 2:
        return 0.0
        
    # Convert annual risk free rate to periodic
    periodic_rf = (1 + risk_free_rate) ** (1 / periods_per_year) - 1
    
    excess_returns = returns_arr - periodic_rf
    mean_excess = np.mean(excess_returns)
    std_excess = np.std(excess_returns, ddof=1)
    
    if std_excess == 0:
        return 0.0
        
    sharpe = (mean_excess / std_excess) * np.sqrt(periods_per_year)
    return float(sharpe)

def simulate_strategy_returns(prices: list, signals: list) -> list:
    """Simulate returns of a basic long/short strategy based on AI signals.
    
    Args:
        prices: List of historical prices.
        signals: List of signals (+1 for Bullish, -1 for Bearish, 0 for Neutral).
        
    Returns:
        List of strategy returns.
    """
    if len(prices) != len(signals):
        raise ValueError("Prices and signals must be same length.")
        
    returns = []
    # Can only calculate return from t to t+1
    for i in range(len(prices) - 1):
        price_change = (prices[i+1] - prices[i]) / prices[i]
        # Strategy return = signal at time i * price change at time i+1
        strat_return = signals[i] * price_change
        returns.append(strat_return)
        
    return returns
