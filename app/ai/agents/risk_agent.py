"""Risk Analyst Agent."""

from typing import Dict, Any
import pandas as pd
from .base import BaseAgent
from app.ai.risk import risk_engine

class RiskAgent(BaseAgent):
    """Evaluates various risk dimensions using the XGBoost engine."""

    def __init__(self):
        super().__init__("Risk Analyst")

    def analyze(self, ticker: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        # Fetch feature dataframe from context
        df_records = context.get("features", []) if context else []
        if not df_records:
            return {"status": "No feature data available"}

        df = pd.DataFrame(df_records)
        risk_results = risk_engine.evaluate_risk(df)
        
        return risk_results
