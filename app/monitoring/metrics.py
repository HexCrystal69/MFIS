"""Prometheus metrics definitions.

Centralized metric declarations used across ETL pipelines, cache layer,
feature computation, and API endpoints. All metrics follow Prometheus
naming conventions.
"""

from prometheus_client import (
    Counter,
    Gauge,
    Histogram,
    Info,
    generate_latest,
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    REGISTRY,
)

# ---- Application Info ----
app_info = Info("mfis_app", "MFIS application information")

# ---- ETL Pipeline Metrics ----
etl_pipeline_duration = Histogram(
    "mfis_etl_pipeline_duration_seconds",
    "Time spent running an ETL pipeline",
    labelnames=["pipeline_name"],
    buckets=[1, 5, 10, 30, 60, 120, 300, 600],
)

etl_pipeline_records_processed = Counter(
    "mfis_etl_pipeline_records_processed_total",
    "Total number of records processed by ETL pipelines",
    labelnames=["pipeline_name"],
)

etl_pipeline_errors = Counter(
    "mfis_etl_pipeline_errors_total",
    "Total number of ETL pipeline errors",
    labelnames=["pipeline_name", "error_type"],
)

etl_pipeline_last_success = Gauge(
    "mfis_etl_pipeline_last_success_timestamp",
    "Timestamp of last successful ETL pipeline run",
    labelnames=["pipeline_name"],
)

# ---- Cache Metrics ----
cache_hits = Counter(
    "mfis_cache_hits_total",
    "Total number of cache hits",
    labelnames=["cache_category"],
)

cache_misses = Counter(
    "mfis_cache_misses_total",
    "Total number of cache misses",
    labelnames=["cache_category"],
)

cache_latency = Histogram(
    "mfis_cache_latency_seconds",
    "Cache operation latency",
    labelnames=["cache_category", "operation"],
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5],
)

# ---- Feature Computation Metrics ----
feature_computation_duration = Histogram(
    "mfis_feature_computation_duration_seconds",
    "Time spent computing features",
    labelnames=["feature_group"],
    buckets=[0.1, 0.5, 1, 2, 5, 10, 30],
)

# ---- API Metrics ----
api_request_duration = Histogram(
    "mfis_api_request_duration_seconds",
    "API request duration",
    labelnames=["method", "endpoint", "status"],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5],
)

api_requests_total = Counter(
    "mfis_api_requests_total",
    "Total API requests",
    labelnames=["method", "endpoint", "status"],
)

# ---- Database Metrics ----
db_query_duration = Histogram(
    "mfis_db_query_duration_seconds",
    "Database query duration",
    labelnames=["query_type"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1],
)


def get_metrics() -> bytes:
    """Generate latest Prometheus metrics in exposition format.

    Returns:
        Bytes containing metrics in Prometheus text format.
    """
    return generate_latest(REGISTRY)


def get_content_type() -> str:
    """Get the content type for Prometheus metrics response.

    Returns:
        MIME type string.
    """
    return CONTENT_TYPE_LATEST
