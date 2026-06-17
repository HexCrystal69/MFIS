"""Tests for new platform API endpoints."""

import pytest
import pytest_asyncio
from datetime import date, datetime, timedelta, timezone

from app.models.stock import Company, Stock
from app.models.market_data import HistoricalPrice
from app.models.news import NewsArticle
from app.models.sentiment import SentimentScore
from app.models.risk import RiskScore

async def setup_mock_stock(db):
    """Inserts a mock stock into the test database."""
    # Check if company already exists to prevent duplication
    from sqlalchemy import select
    res = await db.execute(select(Company).where(Company.ticker == "AAPL"))
    company = res.scalar_one_or_none()
    
    if not company:
        company = Company(
            name="Apple Inc.",
            ticker="AAPL",
            sector="Technology",
            industry="Consumer Electronics",
            market_cap=3000000000000.0,
            description="Apple designs consumer electronics."
        )
        db.add(company)
        await db.flush()
        
        stock = Stock(
            company_id=company.id,
            exchange="NASDAQ",
            currency="USD",
            is_active=True
        )
        db.add(stock)
        await db.flush()
        
        # Insert historical prices
        for i in range(50):
            hp = HistoricalPrice(
                stock_id=stock.id,
                date=date.today() - timedelta(days=50-i),
                open=150.0 + i,
                high=152.0 + i,
                low=148.0 + i,
                close=151.0 + i,
                volume=1000000
            )
            db.add(hp)
            
        # Insert sentiment
        sentiment = SentimentScore(
            source_type="news_article",
            source_id=1,
            ticker="AAPL",
            score=0.8,
            magnitude=0.8,
            positive_score=0.8,
            negative_score=0.0,
            neutral_score=0.2,
            model_used="lexicon_v1",
            analyzed_at=datetime.now(timezone.utc)
        )
        db.add(sentiment)
        
        # Insert Risk score
        risk = RiskScore(
            company_id=company.id,
            risk_type="volatility",
            score=35.0,
            risk_level="Low",
            factors={"score": 0.35, "level": "Low"},
            calculated_at=datetime.now(timezone.utc)
        )
        db.add(risk)
        
        await db.commit()


@pytest.mark.asyncio(loop_scope="session")
async def test_copilot_endpoint(client, db_session):
    """Test the copilot chatbot query endpoint."""
    await setup_mock_stock(db_session)
    
    # 1. Custom chat
    response = await client.post("/api/copilot/query", json={"query": "What is the industry of AAPL?"})
    assert response.status_code == 200
    res_data = response.json()
    assert "answer" in res_data
    assert "sources" in res_data
    
    # 2. Pre-baked question: Apple vs Microsoft
    response = await client.post("/api/copilot/query", json={"query": "Compare Apple vs Microsoft."})
    assert response.status_code == 200
    assert "sources" in response.json()


@pytest.mark.asyncio(loop_scope="session")
async def test_rag_endpoint(client, db_session):
    """Test RAG hybrid vector query endpoint."""
    await setup_mock_stock(db_session)
    
    response = await client.post("/api/rag/query", json={"query": "electronics hardware", "top_k": 2})
    assert response.status_code == 200
    res_data = response.json()
    assert "query" in res_data
    assert "answer" in res_data
    assert "sources" in res_data


@pytest.mark.asyncio(loop_scope="session")
async def test_agents_endpoint(client, db_session):
    """Test the Multi-Agent orchestrator router."""
    await setup_mock_stock(db_session)
    
    response = await client.get("/api/agents/analyze/AAPL")
    assert response.status_code == 200
    res_data = response.json()
    assert res_data["ticker"] == "AAPL"
    assert "thesis" in res_data
    assert "reasoning_chain" in res_data
    assert "detailed_reports" in res_data


@pytest.mark.asyncio(loop_scope="session")
async def test_explainability_endpoint(client, db_session):
    """Test XGBoost SHAP explainability router."""
    await setup_mock_stock(db_session)
    
    response = await client.get("/api/explainability/AAPL")
    assert response.status_code == 200
    res_data = response.json()
    assert res_data["ticker"] == "AAPL"
    assert "risk_scores" in res_data
    assert "features_evaluated" in res_data


@pytest.mark.asyncio(loop_scope="session")
async def test_backtest_endpoint(client, db_session):
    """Test strategy backtester simulator route."""
    await setup_mock_stock(db_session)
    
    response = await client.get("/api/backtesting/run?ticker=AAPL&strategy=momentum&capital=5000")
    assert response.status_code == 200
    res_data = response.json()
    assert res_data["ticker"] == "AAPL"
    assert "metrics" in res_data
    assert "trades" in res_data
    assert "equity_curve" in res_data


@pytest.mark.asyncio(loop_scope="session")
async def test_knowledge_graph_endpoint(client, db_session):
    """Test corporate knowledge graph retrieval endpoint."""
    # Test full graph
    response = await client.get("/api/knowledge-graph")
    assert response.status_code == 200
    res_data = response.json()
    assert "nodes" in res_data
    assert "edges" in res_data
    assert len(res_data["nodes"]) > 0
    
    # Test ticker focus graph
    response2 = await client.get("/api/knowledge-graph?ticker=TSLA")
    assert response2.status_code == 200
    assert response2.json()["ticker"] == "TSLA"


@pytest.mark.asyncio(loop_scope="session")
async def test_monitoring_dashboard_endpoint(client, db_session):
    """Test monitoring stats dashboard endpoint."""
    response = await client.get("/monitoring/dashboard")
    assert response.status_code == 200
    res_data = response.json()
    assert "system_health" in res_data
    assert "cache_performance" in res_data
    assert "pipeline_summary" in res_data
