"""News article model."""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, TimestampMixin


class NewsArticle(Base, TimestampMixin):
    """Financial news article.

    Deduplication is enforced via unique constraint on the article URL.
    Ticker mentions stored as a PostgreSQL ARRAY with GIN index for fast containment lookups.
    """

    __tablename__ = "news_articles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(1000), nullable=False)
    source: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    published_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    author: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    tickers: Mapped[Optional[list]] = mapped_column(ARRAY(String(20)), nullable=True)
    metadata_extra: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True, default=dict)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="en")

    __table_args__ = (
        UniqueConstraint("url", name="uq_news_articles_url"),
        Index("ix_news_articles_tickers", "tickers", postgresql_using="gin"),
        Index("ix_news_articles_source", "source"),
        Index("ix_news_articles_published_at", "published_at"),
    )

    def __repr__(self) -> str:
        return f"<NewsArticle(id={self.id}, title='{self.title[:50]}...', source='{self.source}')>"
