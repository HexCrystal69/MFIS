"""Prediction model."""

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


class Prediction(Base, TimestampMixin):
    """Price or trend predictions from ML models.

    Stores model output with confidence intervals, horizons, and the features
    used for reproducibility and auditability.
    """

    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_version: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    prediction_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="price"
    )  # price, trend, volatility
    predicted_value: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    upper_bound: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lower_bound: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    target_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    actual_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    features_used: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True, default=dict)
    predicted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    # Relationship
    stock: Mapped["Stock"] = relationship("Stock", back_populates="predictions")

    __table_args__ = (
        Index("ix_predictions_stock_created", "stock_id", "created_at"),
        Index("ix_predictions_model", "model_name"),
        Index("ix_predictions_target_date", "target_date"),
    )

    def __repr__(self) -> str:
        return (
            f"<Prediction(stock_id={self.stock_id}, model='{self.model_name}', "
            f"value={self.predicted_value}, horizon={self.horizon_days}d)>"
        )
