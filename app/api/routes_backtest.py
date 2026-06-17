"""Backtesting API routes."""

import logging
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Query, HTTPException

from app.cache.layer import CacheCategory, cache_layer
from app.features.backtesting import backtest_engine

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/backtesting", tags=["backtesting"])


@router.get("/run")
async def run_backtest_endpoint(
    ticker: str = Query(..., description="Stock ticker symbol (e.g. AAPL)"),
    strategy: str = Query(..., description="Trading strategy (sentiment, momentum, hybrid)"),
    capital: float = Query(10000.0, ge=100.0, description="Initial investment capital"),
    start_date: Optional[date] = Query(None, description="Start date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="End date (YYYY-MM-DD)"),
):
    """Execute a backtest simulation for a stock ticker and strategy.

    Cached for 1 hour.
    """
    ticker = ticker.upper()
    strategy = strategy.lower()
    
    if strategy not in ["sentiment", "momentum", "hybrid"]:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid strategy '{strategy}'. Options: sentiment, momentum, hybrid"
        )
        
    # Check Cache
    cache_key = f"{ticker}:{strategy}:{capital}:{start_date}:{end_date}"
    cached = await cache_layer.get(CacheCategory.PREDICTIONS, cache_key)
    if cached:
        logger.info(f"Returning cached backtest for key: {cache_key}")
        return cached
        
    # Run simulation
    try:
        results = await backtest_engine.run_backtest(
            ticker=ticker,
            strategy=strategy,
            initial_capital=capital,
            start_date=start_date,
            end_date=end_date
        )
        
        if "error" in results:
            raise HTTPException(status_code=400, detail=results["error"])
            
        # Cache results (use category PREDICTIONS for simple grouping since it is related to performance tests)
        await cache_layer.set(CacheCategory.PREDICTIONS, cache_key, data=results)
        
        return results
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed running backtest for {ticker}: {e}")
        raise HTTPException(status_code=500, detail=f"Internal backtest error: {e}")
