"""Base class for Financial Agents."""

from typing import Dict, Any

class BaseAgent:
    """Abstract base class for all financial agents."""

    def __init__(self, name: str):
        self.name = name

    def analyze(self, ticker: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        """Perform analysis for a specific ticker.
        
        Args:
            ticker: Stock ticker symbol.
            context: Additional data provided by the Coordinator.
            
        Returns:
            Dict containing the analysis results.
        """
        raise NotImplementedError("Subclasses must implement analyze()")
