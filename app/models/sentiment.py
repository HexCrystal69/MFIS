"""Sentiment score model."""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime,
    Float,
    Index,
    Integer,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, TimestampMixin


class SentimentScore(Base, TimestampMixin):
    """Sentiment analysis results linked to source content.

    Stores sentiment scores derived from news articles, social media, or other text.
    The source_type + source_id pair references the originating content.
    """

    __tablename__ = "sentiment_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # news_article, social_media, filing
    source_id: Mapped[int] = mapped_column(Integer, nullable=False)
    ticker: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    score: Mapped[float] = mapped_column(Float, nullable=False)  # -1.0 to 1.0
    magnitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # 0.0 to 1.0
    positive_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    negative_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    neutral_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    model_used: Mapped[str] = mapped_column(String(100), nullable=False, default="lexicon_v1")
    model_version: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    metadata_extra: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True, default=dict)
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        Index("ix_sentiment_scores_ticker_created", "ticker", "created_at"),
        Index("ix_sentiment_scores_source", "source_type", "source_id"),
        Index("ix_sentiment_scores_analyzed_at", "analyzed_at"),
    )

    def __repr__(self) -> str:
        return (
            f"<SentimentScore(ticker='{self.ticker}', score={self.score}, "
            f"source={self.source_type}:{self.source_id})>"
        )
