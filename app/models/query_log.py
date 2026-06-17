"""Query log model for API usage tracking."""

from typing import Optional

from sqlalchemy import (
    Boolean,
    Float,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, TimestampMixin


class QueryLog(Base, TimestampMixin):
    """API query log for observability and analytics.

    Tracks every API request including query text, response time, cache hits,
    and results metadata. Used for performance monitoring and usage analytics.
    """

    __tablename__ = "query_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    query_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    query_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # stock_lookup, feature_query, prediction, etl_trigger
    endpoint: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    method: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    status_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response_time_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cache_hit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    result_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    request_metadata: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True, default=dict)

    __table_args__ = (
        Index("ix_query_logs_created_at", "created_at"),
        Index("ix_query_logs_query_type", "query_type"),
        Index("ix_query_logs_user_id", "user_id"),
        Index("ix_query_logs_cache_hit", "cache_hit"),
    )

    def __repr__(self) -> str:
        return (
            f"<QueryLog(id={self.id}, type='{self.query_type}', "
            f"response_time={self.response_time_ms}ms, cache_hit={self.cache_hit})>"
        )
