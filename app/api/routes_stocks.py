"""Stock data API routes."""

import logging
from datetime import date, datetime, timezone
from typing import Optional, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache.layer import CacheCategory, cache_layer
from app.database import get_session
from app.models.market_data import HistoricalPrice
from app.models.stock import Company, Stock
from app.models.query_log import QueryLog
from app.security import verify_token

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/stocks", tags=["stocks"])


@router.get("/{ticker}")
async def get_stock(
    ticker: str,
    db: AsyncSession = Depends(get_session),
    token: Dict[str, Any] = Depends(verify_token),
):
    """Get stock and company information by ticker symbol.

    Cached with 5-minute TTL.
    
    Requires: JWT authentication token in Authorization header.
    """
    ticker = ticker.upper()
    cache_hit = False

    # Check cache
    cached = await cache_layer.get(CacheCategory.STOCK_QUERY, ticker, "latest")
    if cached:
        cache_hit = True
        await _log_query(db, "stock_lookup", ticker, cache_hit=True)
        return cached

    # Ensure ticker data exists
    from app.services.ingestion import ensure_ticker_data
    await ensure_ticker_data(ticker, db)

    # Query database
    result = await db.execute(
        select(Company).where(Company.ticker == ticker)
    )
    company = result.scalar_one_or_none()

    if not company:
        raise HTTPException(status_code=404, detail=f"Ticker '{ticker}' not found")

    result = await db.execute(
        select(Stock).where(Stock.company_id == company.id).limit(1)
    )
    stock = result.scalar_one_or_none()

    # Get latest price
    latest_price = None
    price_change_pct = None
    if stock:
        result = await db.execute(
            select(HistoricalPrice)
            .where(HistoricalPrice.stock_id == stock.id)
            .order_by(HistoricalPrice.date.desc())
            .limit(2)
        )
        recent_prices = result.scalars().all()
        if recent_prices:
            latest_price = recent_prices[0].close
            if len(recent_prices) > 1:
                prev_close = recent_prices[1].close
                if prev_close > 0:
                    price_change_pct = round(
                        (latest_price - prev_close) / prev_close * 100, 2
                    )

    response = {
        "company": {
            "id": company.id,
            "name": company.name,
            "ticker": company.ticker,
            "sector": company.sector,
            "industry": company.industry,
            "market_cap": company.market_cap,
            "description": company.description,
            "country": company.country,
            "website": company.website,
            "employees": company.employees,
        },
        "stock": {
            "id": stock.id if stock else None,
            "exchange": stock.exchange if stock else None,
            "currency": stock.currency if stock else None,
            "is_active": stock.is_active if stock else None,
        },
        "latest_price": latest_price,
        "price_change_pct": price_change_pct,
    }

    # Cache result
    await cache_layer.set(CacheCategory.STOCK_QUERY, ticker, "latest", data=response)
    await _log_query(db, "stock_lookup", ticker, cache_hit=False)

    return response


@router.get("/{ticker}/prices")
async def get_stock_prices(
    ticker: str,
    start_date: Optional[date] = Query(None, description="Start date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="End date (YYYY-MM-DD)"),
    limit: int = Query(252, le=2520, description="Max records to return"),
    db: AsyncSession = Depends(get_session),
):
    """Get historical prices for a ticker within a date range.

    Cached with 15-minute TTL.
    """
    ticker = ticker.upper()

    # Build cache key
    cache_key_parts = [ticker, str(start_date), str(end_date), str(limit)]
    cached = await cache_layer.get(CacheCategory.HISTORICAL_DATA, *cache_key_parts)
    if cached:
        await _log_query(db, "price_query", ticker, cache_hit=True)
        return cached

    # Ensure ticker data exists
    from app.services.ingestion import ensure_ticker_data
    await ensure_ticker_data(ticker, db)

    # Get stock
    result = await db.execute(
        select(Stock.id)
        .join(Company, Stock.company_id == Company.id)
        .where(Company.ticker == ticker)
        .limit(1)
    )
    stock_id = result.scalar_one_or_none()

    if not stock_id:
        raise HTTPException(status_code=404, detail=f"Ticker '{ticker}' not found")

    # Build query
    query = select(HistoricalPrice).where(HistoricalPrice.stock_id == stock_id)

    if start_date:
        query = query.where(HistoricalPrice.date >= start_date)
    if end_date:
        query = query.where(HistoricalPrice.date <= end_date)

    query = query.order_by(HistoricalPrice.date.desc()).limit(limit)

    result = await db.execute(query)
    prices = result.scalars().all()

    response = {
        "ticker": ticker,
        "count": len(prices),
        "prices": [
            {
                "date": p.date.isoformat(),
                "open": p.open,
                "high": p.high,
                "low": p.low,
                "close": p.close,
                "adj_close": p.adj_close,
                "volume": p.volume,
            }
            for p in prices
        ],
    }

    await cache_layer.set(CacheCategory.HISTORICAL_DATA, *cache_key_parts, data=response)
    await _log_query(db, "price_query", ticker, cache_hit=False)

    return response


@router.get("")
async def list_stocks(
    sector: Optional[str] = Query(None, description="Filter by sector"),
    active_only: bool = Query(True, description="Only show active stocks"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_session),
):
    """List all tracked stocks with optional filtering."""
    query = select(Company).join(Stock, Stock.company_id == Company.id)

    if sector:
        query = query.where(Company.sector == sector)
    if active_only:
        query = query.where(Stock.is_active.is_(True))

    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_query)).scalar() or 0

    # Paginate
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size).order_by(Company.ticker)

    result = await db.execute(query)
    companies = result.scalars().all()

    return {
        "stocks": [
            {
                "ticker": c.ticker,
                "name": c.name,
                "sector": c.sector,
                "industry": c.industry,
                "market_cap": c.market_cap,
            }
            for c in companies
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


async def _log_query(
    db: AsyncSession,
    query_type: str,
    query_text: str,
    cache_hit: bool = False,
) -> None:
    """Log an API query for analytics."""
    try:
        log = QueryLog(
            query_type=query_type,
            query_text=query_text,
            cache_hit=cache_hit,
        )
        db.add(log)
    except Exception as e:
        logger.debug(f"Failed to log query: {e}")
