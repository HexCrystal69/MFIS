"""Database seeding and ML models initialization script."""

import asyncio
import logging
import random
from datetime import date, datetime, timedelta, timezone
from typing import List, Dict, Any

import numpy as np
import pandas as pd
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_standalone_session, engine
from app.models import Base
from app.models.stock import Company, Stock
from app.models.market_data import HistoricalPrice
from app.models.news import NewsArticle
from app.models.earnings import EarningsReport
from app.models.sentiment import SentimentScore
from app.models.risk import RiskScore
from app.models.prediction import Prediction
from app.features.store import feature_store
from app.ai.forecasting import forecasting_engine
from app.ai.risk import risk_engine
from app.ai.rag import rag_engine

logger = logging.getLogger(__name__)

# Core list of features expected by the system (matching computed groups)
ALL_FEATURE_COLUMNS = [
    # Technical
    "sma_20", "sma_50", "sma_200", "ema_12", "ema_26", "rsi_14", "macd", "macd_signal", "macd_histogram",
    "bb_upper", "bb_middle", "bb_lower", "bb_width", "bb_pct", "stoch_k", "stoch_d", "vwap", "adx",
    "adx_pos", "adx_neg", "obv", "roc_12", "williams_r", "cci_20", "price_to_sma_20", "price_to_sma_50", "price_to_sma_200",
    # Volatility
    "realized_vol_20d", "realized_vol_60d", "realized_vol_252d", "parkinson_vol_20d", "parkinson_vol_60d",
    "garman_klass_vol_20d", "garman_klass_vol_60d", "atr_14", "atr_14_pct", "relative_volume_20d",
    "vol_ratio_20_60", "max_drawdown_20d", "max_drawdown_60d", "return_skewness_20d", "return_kurtosis_20d",
    # Sentiment
    "avg_sentiment_7d", "avg_sentiment_14d", "avg_sentiment_30d", "sentiment_momentum_7d", "sentiment_momentum_14d",
    "sentiment_momentum_30d", "news_volume_7d", "news_volume_14d", "news_volume_30d", "max_sentiment_7d",
    "max_sentiment_14d", "max_sentiment_30d", "min_sentiment_7d", "min_sentiment_14d", "min_sentiment_30d", "news_volume_zscore",
    # Fundamental
    "pe_ratio", "pe_ratio_ttm", "forward_pe", "ps_ratio_ttm", "pb_ratio", "ev_ebitda_ttm", "gross_margin",
    "operating_margin", "net_margin", "ebitda_margin", "debt_to_equity", "liabilities_to_equity", "roe_ttm",
    "roa_ttm", "revenue_growth_qoq", "eps_growth_qoq", "revenue_growth_yoy", "eps_growth_yoy",
    "net_income_growth_yoy", "earnings_surprise"
]

COMPANIES_DATA = [
    {
        "ticker": "AAPL",
        "name": "Apple Inc.",
        "sector": "Technology",
        "industry": "Consumer Electronics",
        "market_cap": 3150000000000.0,
        "cik_number": "0000320193",
        "description": "Apple Inc. designs, manufactures, and markets smartphones, personal computers, tablets, wearables, and accessories, and sells various related services worldwide.",
        "country": "United States",
        "website": "https://www.apple.com",
        "employees": 164000,
        "initial_price": 180.0,
        "drift": 0.05
    },
    {
        "ticker": "TSLA",
        "name": "Tesla Inc.",
        "sector": "Consumer Cyclical",
        "industry": "Auto Manufacturers",
        "market_cap": 750000000000.0,
        "cik_number": "0001318605",
        "description": "Tesla, Inc. designs, develops, manufactures, sells, and leases fully electric vehicles, energy generation and storage systems, and offers services related to its products.",
        "country": "United States",
        "website": "https://www.tesla.com",
        "employees": 140000,
        "initial_price": 170.0,
        "drift": 0.02
    },
    {
        "ticker": "MSFT",
        "name": "Microsoft Corporation",
        "sector": "Technology",
        "industry": "Software - Infrastructure",
        "market_cap": 3300000000000.0,
        "cik_number": "0000789019",
        "description": "Microsoft Corporation develops, licenses, and supports software, services, devices, and solutions worldwide, featuring Azure cloud and AI capabilities.",
        "country": "United States",
        "website": "https://www.microsoft.com",
        "employees": 221000,
        "initial_price": 380.0,
        "drift": 0.04
    },
    {
        "ticker": "NVDA",
        "name": "NVIDIA Corporation",
        "sector": "Technology",
        "industry": "Semiconductors",
        "market_cap": 3100000000000.0,
        "cik_number": "0001045810",
        "description": "NVIDIA Corporation designs graphics processing units (GPUs) for the gaming and professional markets, as well as system on a chip units for the mobile computing and automotive market.",
        "country": "United States",
        "website": "https://www.nvidia.com",
        "employees": 296000,
        "initial_price": 95.0,
        "drift": 0.15
    }
]


def generate_price_history(initial_price: float, drift: float, days: int = 300) -> List[Dict[str, Any]]:
    """Generate mock historical price walk."""
    prices = []
    current_date = datetime.now().date() - timedelta(days=days)
    close_price = initial_price
    
    random.seed(42)  # Deterministic seed
    
    for i in range(days):
        # Add random walk component with drift
        change_pct = random.normalvariate(drift / 252, 0.018)
        close_price = max(5.0, close_price * (1 + change_pct))
        
        # Intra-day range
        high_pct = random.uniform(0.005, 0.02)
        low_pct = random.uniform(0.005, 0.02)
        
        high_price = close_price * (1 + high_pct)
        low_price = close_price * (1 - low_pct)
        open_price = random.uniform(low_price, high_price)
        
        volume = int(random.lognormvariate(15, 0.8))
        
        prices.append({
            "date": current_date,
            "open": round(open_price, 2),
            "high": round(high_price, 2),
            "low": round(low_price, 2),
            "close": round(close_price, 2),
            "adj_close": round(close_price, 2),
            "volume": volume
        })
        current_date += timedelta(days=1)
        
    return prices


async def seed_all_if_empty():
    """Initializes system components on startup."""
    logger.info("Initializing system on startup...")
    
    # ✅ REMOVED: No longer auto-train risk engine with synthetic data
    # Risk engine requires real training data from actual market conditions
    # If risk analysis is needed, ensure models are properly trained offline
    # and persisted before deployment
    
    logger.info("Risk engine will be initialized when real training data becomes available.")
    logger.info("Alternatively, load pre-trained models from disk during startup.")
    
    # Index RAG from existing database (if any)
    async with get_standalone_session() as session:
        try:
            await index_rag_from_db(session)
        except Exception as e:
            logger.error(f"Failed to index RAG from database: {e}")


async def index_rag_from_db(session: AsyncSession):
    """Fetches articles and reports from DB and populates the in-memory RAG hybrid engine."""
    logger.info("Initializing in-memory RAG index from database documents...")
    
    # Load news
    result = await session.execute(select(NewsArticle))
    articles = result.scalars().all()
    
    # Load earnings reports
    result = await session.execute(select(EarningsReport))
    reports = result.scalars().all()
    
    # Skip if no documents - avoid loading heavy models on first startup
    if not articles and not reports:
        logger.info("No documents found in database. Skipping RAG initialization.")
        return
    
    rag_docs = []
    for art in articles:
        rag_docs.append({
            "id": f"news_{art.id}",
            "text": f"Title: {art.title}\nContent: {art.content}\nSource: {art.source}\nTickers: {', '.join(art.tickers or [])}",
            "metadata": {"type": "news", "tickers": art.tickers, "url": art.url}
        })
        
    for r in reports:
        comp_res = await session.execute(select(Company.ticker).where(Company.id == r.company_id))
        comp_ticker = comp_res.scalar_one_or_none() or "UNKNOWN"
        
        text_content = f"Company: {comp_ticker} Fiscal Year: {r.fiscal_year} Quarter: {r.fiscal_quarter} Earnings Report. Revenue: {r.revenue}, Net Income: {r.net_income}, EPS: {r.eps}, Notes: {r.notes}"
        rag_docs.append({
            "id": f"earnings_{r.id}",
            "text": text_content,
            "metadata": {"type": "earnings", "ticker": comp_ticker}
        })
        
    try:
        rag_engine.add_documents(rag_docs)
        logger.info(f"RAG Engine successfully indexed {len(rag_docs)} documents.")
    except Exception as e:
        logger.error(f"RAG Engine indexing failed: {e}")

