"""Financial metrics model."""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base, TimestampMixin


class FinancialMetric(Base, TimestampMixin):
    """Computed financial metrics and feature store values.

    Generic metric table that stores both raw financial ratios and feature store
    computed values. The metric_name + period uniquely identifies a metric per company.
    """

    __tablename__ = "financial_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    metric_name: Mapped[str] = mapped_column(String(100), nullable=False)
    metric_value: Mapped[float] = mapped_column(Float, nullable=False)
    period: Mapped[str] = mapped_column(String(50), nullable=False)  # e.g., "2024-Q4", "2024-12-31"
    metric_category: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True
    )  # technical, fundamental, sentiment, volatility
    metadata_extra: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True, default=dict)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    # Relationship
    company: Mapped["Company"] = relationship("Company", back_populates="financial_metrics")

    __table_args__ = (
        UniqueConstraint(
            "company_id", "metric_name", "period",
            name="uq_financial_metric_company_name_period",
        ),
        Index("ix_financial_metrics_company_id", "company_id"),
        Index("ix_financial_metrics_metric_name", "metric_name"),
        Index("ix_financial_metrics_category", "metric_category"),
        Index("ix_financial_metrics_calculated_at", "calculated_at"),
    )

    def __repr__(self) -> str:
        return (
            f"<FinancialMetric(company_id={self.company_id}, "
            f"name='{self.metric_name}', value={self.metric_value}, period='{self.period}')>"
        )
