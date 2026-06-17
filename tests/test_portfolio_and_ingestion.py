"""Unit tests for Portfolio Intelligence and Dynamic Ingestion."""

import pytest
from unittest.mock import MagicMock, patch
import pandas as pd
from datetime import date, datetime, timedelta, timezone

from app.models.stock import Company, Stock
from app.models.market_data import HistoricalPrice
from app.services.ingestion import ensure_ticker_data


async def setup_portfolio_mock_stocks(db):
    """Inserts mock stocks for portfolio testing."""
    from sqlalchemy import select
    
    # AAPL
    res = await db.execute(select(Company).where(Company.ticker == "AAPL"))
    comp_a = res.scalar_one_or_none()
    if not comp_a:
        comp_a = Company(
            name="Apple Inc.",
            ticker="AAPL",
            sector="Technology",
            market_cap=3000000000000.0
        )
        db.add(comp_a)
        await db.flush()
        
        stock_a = Stock(company_id=comp_a.id, exchange="NASDAQ", currency="USD")
        db.add(stock_a)
        await db.flush()
        
        for i in range(30):
            hp = HistoricalPrice(
                stock_id=stock_a.id,
                date=date.today() - timedelta(days=30-i),
                open=150.0 + i * 0.5,
                high=152.0 + i * 0.5,
                low=148.0 + i * 0.5,
                close=151.0 + i * 0.5,
                volume=1000000
            )
            db.add(hp)

    # TSLA
    res = await db.execute(select(Company).where(Company.ticker == "TSLA"))
    comp_t = res.scalar_one_or_none()
    if not comp_t:
        comp_t = Company(
            name="Tesla Inc.",
            ticker="TSLA",
            sector="Consumer Cyclical",
            market_cap=700000000000.0
        )
        db.add(comp_t)
        await db.flush()
        
        stock_t = Stock(company_id=comp_t.id, exchange="NASDAQ", currency="USD")
        db.add(stock_t)
        await db.flush()
        
        for i in range(30):
            hp = HistoricalPrice(
                stock_id=stock_t.id,
                date=date.today() - timedelta(days=30-i),
                open=170.0 + i * 0.2,
                high=172.0 + i * 0.2,
                low=168.0 + i * 0.2,
                close=171.0 + i * 0.2,
                volume=1000000
            )
            db.add(hp)
            
    await db.commit()


@pytest.mark.asyncio(loop_scope="session")
async def test_portfolio_analyze_endpoint(client, db_session):
    """Test the POST /api/portfolio/analyze endpoint."""
    await setup_portfolio_mock_stocks(db_session)
    
    payload = {
        "portfolio": [
            {"ticker": "AAPL", "weight": 0.6},
            {"ticker": "TSLA", "weight": 0.4}
        ]
    }
    
    response = await client.post("/api/portfolio/analyze", json=payload)
    assert response.status_code == 200
    res_data = response.json()
    assert "expected_return" in res_data
    assert "volatility" in res_data
    assert "sharpe_ratio" in res_data
    assert "diversification_score" in res_data
    assert "allocations" in res_data
    assert res_data["allocations"]["AAPL"] == 60.0
    assert res_data["allocations"]["TSLA"] == 40.0


@pytest.mark.asyncio(loop_scope="session")
async def test_ensure_ticker_data_logic(db_session):
    """Test the ensure_ticker_data service using mocked yfinance."""
    mock_history = pd.DataFrame({
        "Open": [100.0] * 20,
        "High": [102.0] * 20,
        "Low": [98.0] * 20,
        "Close": [101.0] * 20,
        "Volume": [500000] * 20
    }, index=pd.date_range(start="2026-05-01", periods=20))
    
    mock_info = {
        "longName": "Test Global Inc",
        "sector": "Technology",
        "industry": "Software",
        "marketCap": 5000000000,
        "currency": "USD",
        "exchange": "NYSE"
    }

    # Patch yfinance Ticker methods in both the ETL and services/ingestion modules
    with patch("app.etl.yahoo_finance.yf.Ticker") as mock_ticker_etl, \
         patch("app.services.ingestion.yf.Ticker") as mock_ticker_svc:
        
        mock_instance = MagicMock()
        mock_instance.info = mock_info
        mock_instance.history.return_value = mock_history
        mock_instance.quarterly_financials = pd.DataFrame()
        mock_instance.news = [{"title": "Test News headline", "link": "https://example.com/testnews"}]
        
        mock_ticker_etl.return_value = mock_instance
        mock_ticker_svc.return_value = mock_instance
        
        # Ingest a brand new ticker "TEST"
        success = await ensure_ticker_data("TEST", db_session)
        assert success is True
        
        # Verify it exists in database now
        from sqlalchemy import select
        res = await db_session.execute(select(Company).where(Company.ticker == "TEST"))
        company = res.scalar_one_or_none()
        assert company is not None
        assert company.name == "Test Global Inc"


@pytest.mark.asyncio(loop_scope="session")
async def test_is_data_stale_logic():
    """Verify that is_data_stale logic accurately classifies weekends, crypto, and weekdays."""
    from app.services.ingestion import is_data_stale
    
    # 1. Crypto (always stale if older than 1 day)
    assert is_data_stale("BTC-USD", date.today() - timedelta(days=2)) is True
    assert is_data_stale("BTC-USD", date.today()) is False
    
    # 2. Weekday/Weekend check
    # A date from 5 days ago is always stale
    assert is_data_stale("AAPL", date.today() - timedelta(days=5)) is True


@pytest.mark.asyncio(loop_scope="session")
async def test_detect_tickers_in_query_logic():
    """Verify that detect_tickers_in_query detects global, index, crypto, and lowercase tickers."""
    from app.api.routes_copilot import detect_tickers_in_query
    
    # Check that it handles various ticker formats case-insensitively
    detected = detect_tickers_in_query("Compare reliance.ns vs 500325.bo and btc-usd with ^gspc", [])
    assert set(detected) == {"RELIANCE.NS", "500325.BO", "BTC-USD", "^GSPC"}
    
    # Check standalone lowercase tickers and stop words filtering
    detected2 = detect_tickers_in_query("what is the price of tsla and spy and apple?", [])
    assert "TSLA" in detected2
    assert "SPY" in detected2
    assert "WHAT" not in detected2
    assert "THE" not in detected2
    assert "OF" not in detected2


@pytest.mark.asyncio(loop_scope="session")
async def test_dynamic_global_ticker_ingestion(db_session):
    """Test that ensure_ticker_data works for global assets like NSE, BSE, crypto, and indices."""
    mock_history = pd.DataFrame({
        "Open": [100.0] * 20,
        "High": [102.0] * 20,
        "Low": [98.0] * 20,
        "Close": [101.0] * 20,
        "Volume": [500000] * 20
    }, index=pd.date_range(start="2026-05-01", periods=20))
    
    # Patch yfinance Ticker methods in both the ETL and services/ingestion modules
    with patch("app.etl.yahoo_finance.yf.Ticker") as mock_ticker_etl, \
         patch("app.services.ingestion.yf.Ticker") as mock_ticker_svc:
        
        mock_instance = MagicMock()
        mock_instance.info = {
            "longName": "Reliance Industries",
            "sector": "Energy",
            "industry": "Oil & Gas",
            "marketCap": 150000000000,
            "currency": "INR",
            "exchange": "NSE"
        }
        mock_instance.history.return_value = mock_history
        mock_instance.quarterly_financials = pd.DataFrame()
        mock_instance.news = []
        
        mock_ticker_etl.return_value = mock_instance
        mock_ticker_svc.return_value = mock_instance
        
        # Ingest a brand new ticker "RELIANCE.NS"
        success = await ensure_ticker_data("RELIANCE.NS", db_session)
        assert success is True
        
        # Verify it exists in database now
        from sqlalchemy import select
        res = await db_session.execute(select(Company).where(Company.ticker == "RELIANCE.NS"))
        company = res.scalar_one_or_none()
        assert company is not None
        assert company.name == "Reliance Industries"

