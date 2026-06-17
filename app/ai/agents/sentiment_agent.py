"""Sentiment Analyst Agent."""

from typing import Dict, Any
from .base import BaseAgent
from app.ai.sentiment import sentiment_engine

class SentimentAgent(BaseAgent):
    """Analyzes recent news and filings to determine overall sentiment."""

    def __init__(self):
        super().__init__("Sentiment Analyst")

    def analyze(self, ticker: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        # In a real scenario, fetch recent news from the DB for the ticker
        # Here we mock the context fetch for demonstration
        news_texts = context.get("news", []) if context else []
        
        if not news_texts:
            return {"status": "No news available", "overall_sentiment": "Neutral"}

        results = sentiment_engine.analyze_batch(news_texts)
        
        # Aggregate sentiment
        bullish = sum(1 for r in results if r["label"] == "Bullish")
        bearish = sum(1 for r in results if r["label"] == "Bearish")
        neutral = sum(1 for r in results if r["label"] == "Neutral")
        
        total = len(results)
        if bullish > bearish and bullish > neutral:
            overall = "Bullish"
        elif bearish > bullish and bearish > neutral:
            overall = "Bearish"
        else:
            overall = "Neutral"

        return {
            "overall_sentiment": overall,
            "counts": {"bullish": bullish, "bearish": bearish, "neutral": neutral, "total": total},
            "confidence": sum(r["confidence"] for r in results) / total if total > 0 else 0
        }
