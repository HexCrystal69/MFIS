"""Pydantic schemas for news data."""

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict


class NewsArticleResponse(BaseModel):
    """Schema for news article API response."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    source: str
    url: str
    published_at: Optional[datetime] = None
    summary: Optional[str] = None
    author: Optional[str] = None
    tickers: Optional[List[str]] = None
    language: str = "en"
    created_at: datetime


class NewsListResponse(BaseModel):
    """Response for listing news articles."""
    articles: List[NewsArticleResponse]
    total: int
    page: int
    page_size: int
