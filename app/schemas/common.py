"""Common Pydantic schemas shared across the API."""

from datetime import datetime
from typing import Any, Generic, List, Optional, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class HealthResponse(BaseModel):
    """Basic health check response."""
    status: str
    timestamp: datetime
    version: str


class DetailedHealthResponse(BaseModel):
    """Detailed health check with component statuses."""
    status: str
    timestamp: datetime
    version: str
    components: dict[str, Any]
    etl_status: dict[str, Any]
    cache_stats: dict[str, Any]


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated response wrapper."""
    items: List[T]
    total: int
    page: int
    page_size: int
    total_pages: int


class ErrorResponse(BaseModel):
    """Standard error response."""
    error: str
    detail: Optional[str] = None
    timestamp: datetime


class ETLTriggerResponse(BaseModel):
    """Response when manually triggering an ETL pipeline."""
    pipeline: str
    status: str
    message: str
    triggered_at: datetime


class ETLStatusResponse(BaseModel):
    """Status of all ETL pipelines."""
    pipelines: dict[str, Any]
    timestamp: datetime


class MonitoringDashboardResponse(BaseModel):
    """System monitoring dashboard response."""
    system_health: str
    pipeline_status: dict[str, Any]
    cache_performance: dict[str, Any]
    database_stats: dict[str, Any]
    timestamp: datetime
