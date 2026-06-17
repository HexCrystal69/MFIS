"""Coordinator Agent.

Aggregates insights from all specialist agents to form a cohesive thesis.
"""

import logging
from typing import Dict, Any

from app.ai.agents.sentiment_agent import SentimentAgent
from app.ai.agents.risk_agent import RiskAgent
from app.ai.agents.forecast_agent import ForecastAgent
from app.ai.agents.fundamental_agent import FundamentalAgent

logger = logging.getLogger(__name__)


class CoordinatorAgent:
    """Orchestrates multiple agents to generate a synthesized report."""

    def __init__(self):
        self.logger = logging.getLogger(f"{__name__}.CoordinatorAgent")
        self.agents = {
            "sentiment": SentimentAgent(),
            "risk": RiskAgent(),
            "forecast": ForecastAgent(),
            "fundamental": FundamentalAgent()
        }

    def generate_thesis(self, ticker: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Run all agents and aggregate their results.
        
        Args:
            ticker: Stock ticker.
            context: Dictionary containing 'news', 'features', 'historical_prices'.
            
        Returns:
            Aggregated investment thesis and individual agent reports.
        """
        self.logger.info(f"Generating multi-agent thesis for {ticker}...")
        
        reports = {}
        for name, agent in self.agents.items():
            try:
                reports[name] = agent.analyze(ticker, context)
            except Exception as e:
                self.logger.error(f"Agent {name} failed: {e}")
                reports[name] = {"error": str(e)}

        # Synthesis Logic
        thesis = self._synthesize(ticker, reports)
        
        return {
            "ticker": ticker,
            "thesis": thesis,
            "detailed_reports": reports
        }

    def _synthesize(self, ticker: str, reports: Dict[str, Any]) -> str:
        """Synthesize a summary based on agent outputs."""
        sentiment = reports.get("sentiment", {}).get("overall_sentiment", "Unknown")
        
        risk_data = reports.get("risk", {})
        high_risks = []
        if isinstance(risk_data, dict) and "error" not in risk_data:
            for r_type, r_info in risk_data.items():
                if isinstance(r_info, dict) and r_info.get("level") == "High":
                    high_risks.append(r_type.replace("_risk", ""))
                    
        forecast = reports.get("forecast", {}).get("forecasts", {})
        f_30_day = forecast.get("30_day")
        
        parts = [f"Investment Thesis for {ticker}:"]
        parts.append(f"1. Sentiment is currently {sentiment}.")
        
        if high_risks:
            parts.append(f"2. Warning: High risk detected in areas: {', '.join(high_risks)}.")
        else:
            parts.append("2. Risk levels appear manageable across evaluated dimensions.")
            
        if f_30_day:
            parts.append(f"3. 30-day quantitative forecast indicates a target price of ${f_30_day:.2f}.")
            
        parts.append("4. See Fundamental Analyst report for qualitative insights derived from SEC filings.")
        
        return "\n".join(parts)


# Singleton instance
coordinator = CoordinatorAgent()
