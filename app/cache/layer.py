"""Redis caching layer with TTL, invalidation, and monitoring.

Provides a cache-aside pattern with:
- Key-prefix-based organization
- Configurable TTL per cache category
- Automatic msgpack serialization
- Prometheus hit/miss tracking
- Decorator for endpoint-level caching
"""

import functools
import hashlib
import logging
import time
from typing import Any, Callable, Optional

import msgpack
import orjson

from app.config import settings
from app.redis_client import get_redis
from app.monitoring.metrics import cache_hits, cache_misses, cache_latency

logger = logging.getLogger(__name__)


# ---- Cache key patterns and TTLs ----

class CacheCategory:
    """Cache category definitions with key patterns and TTLs."""

    STOCK_QUERY = "stock_query"
    HISTORICAL_DATA = "historical_data"
    SENTIMENT = "sentiment"
    PREDICTIONS = "predictions"
    FEATURES = "features"

    TTL_MAP = {
        STOCK_QUERY: settings.cache_ttl_stock_query,       # 5 min
        HISTORICAL_DATA: settings.cache_ttl_historical_data, # 15 min
        SENTIMENT: settings.cache_ttl_sentiment,            # 30 min
        PREDICTIONS: settings.cache_ttl_predictions,        # 1 hour
        FEATURES: settings.cache_ttl_features,              # 15 min
    }

    @classmethod
    def get_ttl(cls, category: str) -> int:
        return cls.TTL_MAP.get(category, 300)


def _build_key(prefix: str, *parts: str) -> str:
    """Build a namespaced cache key.

    Args:
        prefix: Cache category prefix.
        *parts: Key components.

    Returns:
        Formatted cache key string.
    """
    return f"mfis:{prefix}:{':'.join(str(p) for p in parts)}"


def _serialize(data: Any) -> bytes:
    """Serialize data to bytes using msgpack with orjson fallback.

    Args:
        data: Data to serialize.

    Returns:
        Serialized bytes.
    """
    try:
        return msgpack.packb(data, use_bin_type=True)
    except (TypeError, ValueError):
        # Fallback to orjson for complex types
        return orjson.dumps(data)


def _deserialize(data: bytes) -> Any:
    """Deserialize bytes back to Python objects.

    Args:
        data: Bytes to deserialize.

    Returns:
        Deserialized Python object.
    """
    try:
        return msgpack.unpackb(data, raw=False)
    except (msgpack.exceptions.UnpackException, ValueError):
        return orjson.loads(data)


class CacheLayer:
    """Redis cache layer with category-based TTL and monitoring.

    Usage:
        cache = CacheLayer()
        await cache.set("stock_query", "AAPL", "latest", data)
        result = await cache.get("stock_query", "AAPL", "latest")
    """

    async def get(self, category: str, *key_parts: str) -> Optional[Any]:
        """Get a value from cache.

        Args:
            category: Cache category (determines TTL behavior).
            *key_parts: Components to build the cache key.

        Returns:
            Cached value or None on miss.
        """
        key = _build_key(category, *key_parts)
        start = time.monotonic()

        try:
            client = await get_redis()
            data = await client.get(key)
            elapsed = time.monotonic() - start

            if data is not None:
                cache_hits.labels(cache_category=category).inc()
                cache_latency.labels(
                    cache_category=category, operation="get_hit"
                ).observe(elapsed)
                return _deserialize(data)
            else:
                cache_misses.labels(cache_category=category).inc()
                cache_latency.labels(
                    cache_category=category, operation="get_miss"
                ).observe(elapsed)
                return None

        except Exception as e:
            logger.error(f"Cache GET error for {key}: {e}")
            cache_misses.labels(cache_category=category).inc()
            return None

    async def set(
        self,
        category: str,
        *args: Any,
        data: Any = None,
        ttl: Optional[int] = None,
    ) -> bool:
        """Set a value in cache.

        Args:
            category: Cache category.
            *args: Key parts (all args except the last if data is None, 
                   or all args if data is provided via keyword).
            data: The data to cache. If None, last positional arg is treated as data.
            ttl: Custom TTL in seconds. Defaults to category TTL.

        Returns:
            True on success, False on failure.
        """
        if data is None and args:
            # Last arg is the data, rest are key parts
            key_parts = args[:-1]
            data = args[-1]
        else:
            key_parts = args

        key = _build_key(category, *[str(p) for p in key_parts])
        ttl = ttl or CacheCategory.get_ttl(category)
        start = time.monotonic()

        try:
            client = await get_redis()
            serialized = _serialize(data)
            await client.setex(key, ttl, serialized)
            elapsed = time.monotonic() - start
            cache_latency.labels(
                cache_category=category, operation="set"
            ).observe(elapsed)
            return True

        except Exception as e:
            logger.error(f"Cache SET error for {key}: {e}")
            return False

    async def delete(self, category: str, *key_parts: str) -> bool:
        """Delete a cache entry.

        Args:
            category: Cache category.
            *key_parts: Components to build the cache key.

        Returns:
            True if key was deleted, False otherwise.
        """
        key = _build_key(category, *key_parts)
        try:
            client = await get_redis()
            result = await client.delete(key)
            return result > 0
        except Exception as e:
            logger.error(f"Cache DELETE error for {key}: {e}")
            return False

    async def invalidate_pattern(self, pattern: str) -> int:
        """Invalidate all keys matching a pattern.

        Args:
            pattern: Redis key pattern (e.g., "mfis:stock_query:AAPL:*").

        Returns:
            Number of keys deleted.
        """
        try:
            client = await get_redis()
            keys = []
            async for key in client.scan_iter(match=f"mfis:{pattern}"):
                keys.append(key)

            if keys:
                deleted = await client.delete(*keys)
                logger.info(f"Invalidated {deleted} cache keys matching '{pattern}'")
                return deleted
            return 0

        except Exception as e:
            logger.error(f"Cache invalidation error for pattern '{pattern}': {e}")
            return 0

    async def invalidate_ticker(self, ticker: str) -> int:
        """Invalidate all cache entries for a specific ticker.

        Called after new data ingestion to ensure fresh data.

        Args:
            ticker: Stock ticker symbol.

        Returns:
            Number of keys invalidated.
        """
        total = 0
        for category in [
            CacheCategory.STOCK_QUERY,
            CacheCategory.HISTORICAL_DATA,
            CacheCategory.SENTIMENT,
            CacheCategory.PREDICTIONS,
            CacheCategory.FEATURES,
        ]:
            total += await self.invalidate_pattern(f"{category}:{ticker}:*")
        return total

    async def get_stats(self) -> dict:
        """Get cache statistics.

        Returns:
            Dict with cache performance stats.
        """
        try:
            client = await get_redis()
            info = await client.info()

            hits = info.get("keyspace_hits", 0)
            misses = info.get("keyspace_misses", 0)
            total = hits + misses

            return {
                "backend": info.get("backend", "redis"),
                "hits": hits,
                "misses": misses,
                "hit_rate": round(hits / total * 100, 2) if total > 0 else 0.0,
                "evicted_keys": info.get("evicted_keys", 0),
            }

        except Exception as e:
            logger.error(f"Failed to get cache stats: {e}")
            return {"backend": "unavailable"}


def cached(category: str, ttl: Optional[int] = None):
    """Decorator for caching endpoint responses.

    Uses a hash of the function arguments as the cache key.

    Args:
        category: Cache category for TTL and monitoring.
        ttl: Optional custom TTL override.

    Usage:
        @cached(CacheCategory.STOCK_QUERY)
        async def get_stock_data(ticker: str):
            ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            # Build cache key from function name and arguments
            key_data = f"{func.__name__}:{args}:{sorted(kwargs.items())}"
            key_hash = hashlib.md5(key_data.encode()).hexdigest()

            cache = CacheLayer()

            # Try cache first
            result = await cache.get(category, key_hash)
            if result is not None:
                return result

            # Cache miss — compute
            result = await func(*args, **kwargs)

            # Store in cache
            await cache.set(category, key_hash, data=result, ttl=ttl)

            return result

        return wrapper

    return decorator


# Singleton instance
cache_layer = CacheLayer()
