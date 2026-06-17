"""Redis client connection and utilities with in-memory fallback.

When Redis is unavailable, transparently falls back to a thread-safe
in-memory cache with TTL support. This allows the app to run in
environments without Redis (dev, testing, preliminary rounds).
"""

import logging
import time
import threading
from typing import Any, Optional

from app.config import settings

logger = logging.getLogger(__name__)

# --- Global state ---
_redis_client = None
_redis_available: bool = False


class InMemoryCache:
    """Thread-safe in-memory cache with TTL support.

    Drop-in replacement for basic Redis operations when Redis is unavailable.
    """

    def __init__(self):
        self._store: dict[str, bytes] = {}
        self._expiry: dict[str, float] = {}
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0

    def _cleanup_expired(self) -> None:
        """Remove expired keys."""
        now = time.time()
        expired = [k for k, exp in self._expiry.items() if exp <= now]
        for k in expired:
            self._store.pop(k, None)
            self._expiry.pop(k, None)

    async def get(self, key: str) -> Optional[bytes]:
        with self._lock:
            self._cleanup_expired()
            value = self._store.get(key)
            if value is not None:
                self._hits += 1
            else:
                self._misses += 1
            return value

    async def setex(self, key: str, ttl: int, value: bytes) -> bool:
        with self._lock:
            self._store[key] = value
            self._expiry[key] = time.time() + ttl
            return True

    async def delete(self, *keys: str) -> int:
        deleted = 0
        with self._lock:
            for key in keys:
                if key in self._store:
                    del self._store[key]
                    self._expiry.pop(key, None)
                    deleted += 1
        return deleted

    async def ping(self) -> bool:
        return True

    async def info(self, *args) -> dict:
        with self._lock:
            self._cleanup_expired()
            return {
                "connected_clients": 1,
                "used_memory_human": f"{len(self._store)} keys",
                "used_memory_peak_human": "N/A",
                "total_commands_processed": self._hits + self._misses,
                "keyspace_hits": self._hits,
                "keyspace_misses": self._misses,
                "evicted_keys": 0,
                "uptime_in_seconds": 0,
            }

    async def scan_iter(self, match: str = "*"):
        """Async generator to iterate over matching keys."""
        import fnmatch
        with self._lock:
            self._cleanup_expired()
            for key in list(self._store.keys()):
                if fnmatch.fnmatch(key, match):
                    yield key

    async def close(self) -> None:
        with self._lock:
            self._store.clear()
            self._expiry.clear()


# Singleton in-memory cache
_inmemory_cache = InMemoryCache()


_redis_init_attempted: bool = False


async def get_redis():
    """Get the cache client — Redis if available, else in-memory fallback.

    Returns:
        Redis client or InMemoryCache instance.
    """
    global _redis_client, _redis_available, _redis_init_attempted

    if _redis_available and _redis_client is not None:
        return _redis_client

    # Only attempt to connect once — avoid hammering a dead Redis on every request
    if _redis_init_attempted:
        return _inmemory_cache

    _redis_init_attempted = True

    # Try to connect to Redis
    try:
        import redis.asyncio as aioredis
        client = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=False,
            max_connections=20,
            retry_on_timeout=True,
            socket_timeout=5,
            socket_connect_timeout=5,
        )
        await client.ping()
        _redis_client = client
        _redis_available = True
        logger.info(f"Redis connected at {settings.redis_url}")
        return _redis_client
    except Exception as e:
        logger.warning(f"Redis unavailable, using in-memory cache: {e}")
        _redis_available = False
        return _inmemory_cache


async def check_redis_connection() -> bool:
    """Verify cache connectivity for health checks."""
    try:
        client = await get_redis()
        await client.ping()
        return True
    except Exception as e:
        logger.error(f"Cache connection check failed: {e}")
        return False


async def get_redis_info() -> dict:
    """Get cache info for monitoring."""
    try:
        client = await get_redis()
        info = await client.info()
        info["backend"] = "redis" if _redis_available else "in_memory"
        return {
            "backend": info.get("backend", "unknown"),
            "connected_clients": info.get("connected_clients", 0),
            "used_memory_human": info.get("used_memory_human", "N/A"),
            "used_memory_peak_human": info.get("used_memory_peak_human", "N/A"),
            "total_commands_processed": info.get("total_commands_processed", 0),
            "keyspace_hits": info.get("keyspace_hits", 0),
            "keyspace_misses": info.get("keyspace_misses", 0),
            "evicted_keys": info.get("evicted_keys", 0),
            "uptime_in_seconds": info.get("uptime_in_seconds", 0),
        }
    except Exception as e:
        logger.error(f"Failed to get cache info: {e}")
        return {"backend": "unavailable"}


async def close_redis() -> None:
    """Close the cache connection."""
    global _redis_client, _redis_available, _redis_init_attempted
    if _redis_client is not None:
        try:
            await _redis_client.close()
        except Exception:
            pass
        _redis_client = None
        _redis_available = False
        _redis_init_attempted = False
        logger.info("Redis connection closed")
    else:
        await _inmemory_cache.close()
        _redis_init_attempted = False
        logger.info("In-memory cache cleared")
