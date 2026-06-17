"""Forecast Analyst Agent."""

from typing import Dict, Any
import pandas as pd
from .base import BaseAgent
from app.ai.forecasting import forecasting_engine

class ForecastAgent(BaseAgent):
    """Generates price forecasts using the LSTM engine."""

    def __init__(self):
        super().__init__("Forecast Analyst")

    def analyze(self, ticker: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        # Fetch historical prices from context
        price_records = context.get("historical_prices", []) if context else []
        if not price_records:
            return {"status": "No historical price data available"}

        df = pd.DataFrame(price_records)
        predictions = forecasting_engine.forecast(ticker, df)
        
        return {
            "forecasts": predictions,
            "horizon_days": list(predictions.keys()) if predictions else []
        }
