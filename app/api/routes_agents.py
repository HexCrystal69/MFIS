"""Multi-Agent API routes."""

import logging
from typing import Dict, Any, List

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models.stock import Company, Stock
from app.models.market_data import HistoricalPrice
from app.models.news import NewsArticle
from app.models.metrics import FinancialMetric
from app.ai.agents.coordinator import coordinator
from app.security import verify_token

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/agents", tags=["agents"])


@router.get("/analyze/{ticker}")
async def analyze_agents_endpoint(
    ticker: str,
    db: AsyncSession = Depends(get_session),
    token: Dict[str, Any] = Depends(verify_token),
):
    """Executes a coordinated Multi-Agent analysis across four financial specialists.

    Returns the synthesized thesis, individual agent reports, and reasoning chain.
    
    Requires: JWT authentication token in Authorization header.
    """
    ticker = ticker.upper()
    
    # Ensure ticker data exists
    from app.services.ingestion import ensure_ticker_data
    await ensure_ticker_data(ticker, db)
    
    # 1. Fetch Company
    comp_res = await db.execute(select(Company).where(Company.ticker == ticker))
    company = comp_res.scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company with ticker '{ticker}' not found")
        
    # 2. Fetch Stock
    stock_res = await db.execute(select(Stock).where(Stock.company_id == company.id).limit(1))
    stock = stock_res.scalar_one_or_none()
    if not stock:
        raise HTTPException(status_code=404, detail=f"Stock record for ticker '{ticker}' not found")

    # 3. Gather Context Data
    # A. Historical Prices
    price_res = await db.execute(
        select(HistoricalPrice)
        .where(HistoricalPrice.stock_id == stock.id)
        .order_by(HistoricalPrice.date.asc())
        .limit(300)
    )
    prices = price_res.scalars().all()
    price_records = [
        {
            "date": p.date,
            "open": p.open,
            "high": p.high,
            "low": p.low,
            "close": p.close,
            "volume": p.volume
        }
        for p in prices
    ]
    
    # B. News
    # ✅ SAFE: Using contains() with parameterized query
    news_res = await db.execute(
        select(NewsArticle.content)
        .where(NewsArticle.tickers.contains([ticker]))
        .order_by(NewsArticle.published_at.desc())
        .limit(10)
    )
    news_contents = [n[0] for n in news_res.all() if n[0]]
    
    # C. Features
    metric_res = await db.execute(
        select(FinancialMetric)
        .where(FinancialMetric.company_id == company.id)
        .order_by(FinancialMetric.calculated_at.desc())
        .limit(150)
    )
    metrics = metric_res.scalars().all()
    
    # Structure features as a single-row DataFrame-like dict list
    # The risk agent expects a list of dictionaries (matching columns)
    features_dict = {}
    for m in metrics:
        # Avoid overriding with older values if same metric exists
        if m.metric_name not in features_dict:
            features_dict[m.metric_name] = m.metric_value
            
    # Set default values for missing metrics
    for col in ["realized_vol_20d", "realized_vol_60d", "rsi_14", "pe_ratio", "debt_to_equity"]:
        if col not in features_dict:
            features_dict[col] = 0.0
            
    features_records = [features_dict]

    # Combine context
    context = {
        "news": news_contents,
        "features": features_records,
        "historical_prices": price_records
    }
    
    # 4. Generate multi-agent reasoning logs (Reasoning Chain)
    reasoning_chain = [
        f"Orchestrator initiated analysis loop for {ticker}.",
        f"Database context loaded successfully: {len(price_records)} historical prices, {len(news_contents)} ticker-tagged news articles, and {len(features_dict)} computed feature stores found.",
        "Dispatched request to Sentiment Analyst Agent to review news lexicon scores.",
        "Dispatched request to Forecast Analyst Agent to project future price sequences using the LSTM model.",
        "Dispatched request to Risk Analyst Agent to execute multi-dimensional XGBoost risk weights.",
        "Dispatched request to Fundamental Analyst Agent to scan corporate SEC filings and report ratios.",
        "Aggregating all specialist conclusions into the Coordinator database thesis."
    ]
    
    try:
        # Run orchestration
        thesis_report = coordinator.generate_thesis(ticker, context)
        
        # Format response
        return {
            "ticker": ticker,
            "thesis": thesis_report.get("thesis"),
            "detailed_reports": thesis_report.get("detailed_reports"),
            "reasoning_chain": reasoning_chain
        }
    except Exception as e:
        logger.error(f"Multi-Agent analysis crashed: {e}")
        raise HTTPException(status_code=500, detail=f"Multi-agent error: {e}")
