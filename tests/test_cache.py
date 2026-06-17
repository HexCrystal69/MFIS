"""Tests for the Redis caching layer."""

import pytest
import pytest_asyncio
from unittest.mock import AsyncMock, patch, MagicMock

from app.cache.layer import (
    CacheLayer,
    CacheCategory,
    _build_key,
    _serialize,
    _deserialize,
    cached,
)


class TestCacheKeyBuilding:
    """Tests for cache key construction."""

    def test_simple_key(self):
        key = _build_key("stock_query", "AAPL", "latest")
        assert key == "mfis:stock_query:AAPL:latest"

    def test_single_part(self):
        key = _build_key("test", "part")
        assert key == "mfis:test:part"

    def test_multiple_parts(self):
        key = _build_key("features", "AAPL", "technical", "2024-01-15")
        assert key == "mfis:features:AAPL:technical:2024-01-15"


class TestSerialization:
    """Tests for data serialization/deserialization."""

    def test_dict_roundtrip(self):
        data = {"ticker": "AAPL", "price": 150.5, "volume": 1000000}
        serialized = _serialize(data)
        deserialized = _deserialize(serialized)
        assert deserialized == data

    def test_list_roundtrip(self):
        data = [1, 2, 3, "hello", 4.5]
        serialized = _serialize(data)
        deserialized = _deserialize(serialized)
        assert deserialized == data

    def test_nested_structure(self):
        data = {
            "features": {
                "sma_20": 150.0,
                "rsi_14": 65.3,
            },
            "metadata": {
                "computed_at": "2024-01-15T10:00:00Z",
            },
        }
        serialized = _serialize(data)
        deserialized = _deserialize(serialized)
        assert deserialized["features"]["sma_20"] == 150.0

    def test_none_values(self):
        data = {"value": None, "other": "test"}
        serialized = _serialize(data)
        deserialized = _deserialize(serialized)
        assert deserialized["value"] is None


class TestCacheCategory:
    """Tests for cache category configuration."""

    def test_stock_query_ttl(self):
        ttl = CacheCategory.get_ttl(CacheCategory.STOCK_QUERY)
        assert ttl == 300  # 5 minutes

    def test_sentiment_ttl(self):
        ttl = CacheCategory.get_ttl(CacheCategory.SENTIMENT)
        assert ttl == 1800  # 30 minutes

    def test_predictions_ttl(self):
        ttl = CacheCategory.get_ttl(CacheCategory.PREDICTIONS)
        assert ttl == 3600  # 1 hour

    def test_unknown_category_default(self):
        ttl = CacheCategory.get_ttl("unknown_category")
        assert ttl == 300  # Default


class TestCacheLayer:
    """Tests for cache layer operations (mocked Redis)."""

    @pytest.mark.asyncio
    async def test_get_miss_returns_none(self):
        cache = CacheLayer()
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)

        with patch("app.cache.layer.get_redis", return_value=mock_redis):
            result = await cache.get(CacheCategory.STOCK_QUERY, "AAPL", "latest")
            assert result is None

    @pytest.mark.asyncio
    async def test_get_hit_returns_data(self):
        cache = CacheLayer()
        test_data = {"ticker": "AAPL", "price": 150.0}
        serialized = _serialize(test_data)

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=serialized)

        with patch("app.cache.layer.get_redis", return_value=mock_redis):
            result = await cache.get(CacheCategory.STOCK_QUERY, "AAPL", "latest")
            assert result == test_data

    @pytest.mark.asyncio
    async def test_set_calls_redis(self):
        cache = CacheLayer()
        mock_redis = AsyncMock()
        mock_redis.setex = AsyncMock(return_value=True)

        with patch("app.cache.layer.get_redis", return_value=mock_redis):
            result = await cache.set(
                CacheCategory.STOCK_QUERY, "AAPL", "latest",
                data={"price": 150.0}
            )
            assert result is True
            mock_redis.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_delete_calls_redis(self):
        cache = CacheLayer()
        mock_redis = AsyncMock()
        mock_redis.delete = AsyncMock(return_value=1)

        with patch("app.cache.layer.get_redis", return_value=mock_redis):
            result = await cache.delete(CacheCategory.STOCK_QUERY, "AAPL", "latest")
            assert result is True

    @pytest.mark.asyncio
    async def test_error_handling_get(self):
        cache = CacheLayer()
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(side_effect=ConnectionError("Redis down"))

        with patch("app.cache.layer.get_redis", return_value=mock_redis):
            result = await cache.get(CacheCategory.STOCK_QUERY, "AAPL")
            assert result is None  # Should not raise, returns None


class TestCachedDecorator:
    """Tests for the @cached decorator."""

    @pytest.mark.asyncio
    async def test_cached_decorator_caches_result(self):
        call_count = 0

        @cached(CacheCategory.STOCK_QUERY)
        async def expensive_function(ticker: str):
            nonlocal call_count
            call_count += 1
            return {"ticker": ticker, "price": 150.0}

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)  # Cache miss
        mock_redis.setex = AsyncMock(return_value=True)

        with patch("app.cache.layer.get_redis", return_value=mock_redis):
            result = await expensive_function("AAPL")
            assert result["ticker"] == "AAPL"
            assert call_count == 1
