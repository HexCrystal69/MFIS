"""Risk score model."""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base, TimestampMixin


class RiskScore(Base, TimestampMixin):
    """Aggregated risk scores for a company.

    Stores multi-dimensional risk assessments with contributing factors as JSONB.
    Supports multiple risk types (market, credit, operational, etc.) per company.
    """

    __tablename__ = "risk_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    risk_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # market, credit, operational, liquidity, composite
    score: Mapped[float] = mapped_column(Float, nullable=False)  # 0.0 to 100.0
    risk_level: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True
    )  # low, medium, high, critical
    factors: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True, default=dict)
    model_used: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    previous_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    score_change: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    # Relationship
    company: Mapped["Company"] = relationship("Company", back_populates="risk_scores")

    __table_args__ = (
        Index("ix_risk_scores_company_type", "company_id", "risk_type"),
        Index("ix_risk_scores_calculated_at", "calculated_at"),
        Index("ix_risk_scores_risk_level", "risk_level"),
    )

    def __repr__(self) -> str:
        return (
            f"<RiskScore(company_id={self.company_id}, type='{self.risk_type}', "
            f"score={self.score}, level='{self.risk_level}')>"
        )
