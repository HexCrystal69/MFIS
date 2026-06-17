"""Test configuration and fixtures."""

import sys
from unittest.mock import MagicMock, AsyncMock

# Define Mock classes
class MockSentenceTransformer:
    def __init__(self, *args, **kwargs):
        pass
    def get_sentence_embedding_dimension(self):
        return 384
    def get_embedding_dimension(self):
        return 384
    def encode(self, texts, *args, **kwargs):
        import numpy as np
        if isinstance(texts, str):
            return np.zeros(384, dtype=np.float32)
        return np.zeros((len(texts), 384), dtype=np.float32)

class MockCrossEncoder:
    def __init__(self, *args, **kwargs):
        pass
    def predict(self, pairs, *args, **kwargs):
        import numpy as np
        return np.zeros(len(pairs), dtype=np.float32)

# Create a mock module for sentence_transformers
sentence_transformers_mock = MagicMock()
sentence_transformers_mock.SentenceTransformer = MockSentenceTransformer
sentence_transformers_mock.CrossEncoder = MockCrossEncoder
sys.modules['sentence_transformers'] = sentence_transformers_mock

# Create a mock module for transformers
transformers_mock = MagicMock()

class MockModelConfig:
    def __init__(self):
        self.id2label = {0: "positive", 1: "negative", 2: "neutral"}

class MockModel:
    def __init__(self):
        self.config = MockModelConfig()
    def to(self, device):
        return self
    def eval(self):
        return self
    def __call__(self, *args, **kwargs):
        import torch
        mock_output = MagicMock()
        mock_output.logits = torch.tensor([[0.8, 0.1, 0.1]])
        return mock_output

class MockTokenizer:
    def __init__(self, *args, **kwargs):
        pass
    def __call__(self, text_or_texts, *args, **kwargs):
        import torch
        if isinstance(text_or_texts, list):
            n = len(text_or_texts)
        else:
            n = 1
        return {
            "input_ids": torch.zeros((n, 10), dtype=torch.long),
            "attention_mask": torch.ones((n, 10), dtype=torch.long)
        }

mock_pipeline = MagicMock()
mock_pipeline.return_value = [{"generated_text": "Mocked Qwen3 Response text"}]

transformers_mock.AutoTokenizer.from_pretrained = MagicMock(return_value=MockTokenizer())
transformers_mock.AutoModelForSequenceClassification.from_pretrained = MagicMock(return_value=MockModel())
transformers_mock.AutoModelForCausalLM.from_pretrained = MagicMock(return_value=MagicMock())
transformers_mock.pipeline = MagicMock(return_value=mock_pipeline)

sys.modules['transformers'] = transformers_mock

# Mock seed_all_if_empty to prevent database seeding and model training during tests
import app.seed_data
app.seed_data.seed_all_if_empty = AsyncMock()


import asyncio
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import settings
from app.models import Base
# Import all models to ensure Base.metadata is fully populated at startup
from app.models.stock import Company, Stock
from app.models.market_data import HistoricalPrice
from app.models.news import NewsArticle
from app.models.earnings import EarningsReport
from app.models.metrics import FinancialMetric
from app.models.sentiment import SentimentScore
from app.models.risk import RiskScore
from app.models.prediction import Prediction
from app.models.query_log import QueryLog

from app.main import app
from app.database import get_session


# Use a separate test database or in-memory if possible
TEST_DATABASE_URL = settings.database_url


@pytest.fixture(scope="session")
def event_loop():
    """Create an event loop for the test session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="session")
async def test_engine():
    """Create a test database engine."""
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    
    # Dynamically patch the database module engine with the test engine
    import app.database
    old_engine = app.database.engine
    old_session_factory = app.database.async_session_factory
    
    app.database.engine = engine
    app.database.async_session_factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    try:
        yield engine
    finally:
        app.database.engine = old_engine
        app.database.async_session_factory = old_session_factory
        try:
            await engine.dispose()
        except Exception:
            pass


@pytest_asyncio.fixture(scope="session")
async def db_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create a test database session with transaction rollback."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )

    async with session_factory() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture(scope="session")
async def client(db_session) -> AsyncGenerator[AsyncClient, None]:
    """Create a test HTTP client with database session override."""

    async def override_get_session():
        yield db_session

    from app.security import verify_token
    def override_verify_token():
        return {"sub": "test_user"}

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[verify_token] = override_verify_token

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    app.dependency_overrides.clear()


