"""Monitoring and metrics API routes."""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter
from fastapi.responses import Response

from app.monitoring.health import (
    liveness_check,
    readiness_check,
    detailed_health_check,
)
from app.monitoring.metrics import get_metrics, get_content_type
from app.cache.layer import cache_layer
from app.etl.scheduler import get_all_pipeline_status

logger = logging.getLogger(__name__)

router = APIRouter(tags=["monitoring"])


# ---- Health Checks ----

@router.get("/health")
async def health():
    """Liveness probe — is the application running?"""
    return await liveness_check()


@router.get("/health/ready")
async def ready():
    """Readiness probe — are DB and Redis connected?"""
    result = await readiness_check()
    if result["status"] != "ready":
        return Response(
            content=str(result),
            status_code=503,
            media_type="application/json",
        )
    return result


@router.get("/health/detailed")
async def detailed_health():
    """Detailed health check with component status, ETL status, and cache stats."""
    return await detailed_health_check()


# ---- Prometheus Metrics ----

@router.get("/metrics")
async def prometheus_metrics():
    """Prometheus metrics scrape endpoint.

    Returns metrics in Prometheus exposition format.
    """
    metrics_data = get_metrics()
    return Response(
        content=metrics_data,
        media_type=get_content_type(),
    )


# ---- Monitoring Dashboard ----

@router.get("/monitoring/dashboard")
async def monitoring_dashboard():
    """System monitoring dashboard — JSON summary of overall health.

    Returns aggregated data about:
        - System health status
        - ETL pipeline status and next runs
        - Cache performance (hit rate, keys, latency)
        - Recent error summary
    """
    health = await detailed_health_check()
    cache_stats = await cache_layer.get_stats()
    pipeline_status = get_all_pipeline_status()

    # Count pipeline issues
    failed_pipelines = [
        name
        for name, status in pipeline_status.items()
        if status.get("status") == "failed"
    ]

    running_pipelines = [
        name
        for name, status in pipeline_status.items()
        if status.get("status") == "running"
    ]

    return {
        "system_health": health["status"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "components": health["components"],
        "pipeline_summary": {
            "total": len(pipeline_status),
            "running": len(running_pipelines),
            "failed": len(failed_pipelines),
            "running_pipelines": running_pipelines,
            "failed_pipelines": failed_pipelines,
            "details": pipeline_status,
        },
        "cache_performance": {
            "backend": cache_stats.get("backend", "unknown"),
            "hit_rate": cache_stats.get("hit_rate", 0),
            "hits": cache_stats.get("hits", 0),
            "misses": cache_stats.get("misses", 0),
            "evicted_keys": cache_stats.get("evicted_keys", 0),
        },
    }
