"""Fundamental Analyst Agent."""

from typing import Dict, Any
from .base import BaseAgent
from app.ai.rag import rag_engine

class FundamentalAgent(BaseAgent):
    """Analyzes fundamental data and answers financial questions using RAG."""

    def __init__(self):
        super().__init__("Fundamental Analyst")

    def analyze(self, ticker: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        # Evaluate standard questions against the RAG engine
        questions = [
            f"What are the main risks for {ticker}?",
            f"How did {ticker}'s revenue change recently?"
        ]
        
        insights = {}
        for q in questions:
            res = rag_engine.ask(q)
            insights[q] = res["answer"]
            
        return {"fundamental_insights": insights}
