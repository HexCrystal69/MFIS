"""Health check endpoints.

Provides liveness, readiness, and detailed health checks for the application.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict

from app import __version__
from app.database import check_db_connection
from app.redis_client import check_redis_connection, get_redis_info
from app.etl.scheduler import get_all_pipeline_status
from app.cache.layer import cache_layer

logger = logging.getLogger(__name__)


async def liveness_check() -> Dict[str, Any]:
    """Basic liveness check — is the application running?

    Returns:
        Health status dict.
    """
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": __version__,
    }


async def readiness_check() -> Dict[str, Any]:
    """Readiness check — are dependencies (DB, Redis) accessible?

    Returns:
        Health status dict with component connectivity.
    """
    db_ok = await check_db_connection()
    redis_ok = await check_redis_connection()

    is_ready = db_ok and redis_ok

    return {
        "status": "ready" if is_ready else "not_ready",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": __version__,
        "components": {
            "database": "connected" if db_ok else "disconnected",
            "redis": "connected" if redis_ok else "disconnected",
        },
    }


async def detailed_health_check() -> Dict[str, Any]:
    """Comprehensive health check with component details.

    Returns:
        Full system health including DB, Redis, ETL status, and cache stats.
    """
    db_ok = await check_db_connection()
    redis_ok = await check_redis_connection()
    redis_info = await get_redis_info()
    pipeline_status = get_all_pipeline_status()
    cache_stats = await cache_layer.get_stats()

    # Determine overall status
    components_healthy = db_ok and redis_ok
    pipelines_ok = all(
        s.get("status") != "failed"
        for s in pipeline_status.values()
    )
    overall = "healthy" if components_healthy else "degraded"
    if not components_healthy:
        overall = "unhealthy"

    return {
        "status": overall,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": __version__,
        "components": {
            "database": {
                "status": "connected" if db_ok else "disconnected",
                "healthy": db_ok,
            },
            "redis": {
                "status": "connected" if redis_ok else "disconnected",
                "healthy": redis_ok,
                "info": redis_info,
            },
        },
        "etl_status": pipeline_status,
        "cache_stats": cache_stats,
        "pipelines_healthy": pipelines_ok,
    }
