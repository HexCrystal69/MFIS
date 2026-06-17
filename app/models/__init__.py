"""SQLAlchemy ORM models package.

Imports all models so they are registered with the declarative Base
and available for Alembic autogenerate.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for all MFIS models."""
    pass


class TimestampMixin:
    """Mixin that adds created_at and updated_at columns to any model."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


# Import all models so they register with Base.metadata
from app.models.stock import Company, Stock  # noqa: E402, F401
from app.models.market_data import HistoricalPrice  # noqa: E402, F401
from app.models.news import NewsArticle  # noqa: E402, F401
from app.models.earnings import EarningsReport  # noqa: E402, F401
from app.models.metrics import FinancialMetric  # noqa: E402, F401
from app.models.sentiment import SentimentScore  # noqa: E402, F401
from app.models.risk import RiskScore  # noqa: E402, F401
from app.models.prediction import Prediction  # noqa: E402, F401
from app.models.query_log import QueryLog  # noqa: E402, F401

__all__ = [
    "Base",
    "TimestampMixin",
    "Company",
    "Stock",
    "HistoricalPrice",
    "NewsArticle",
    "EarningsReport",
    "FinancialMetric",
    "SentimentScore",
    "RiskScore",
    "Prediction",
    "QueryLog",
]
