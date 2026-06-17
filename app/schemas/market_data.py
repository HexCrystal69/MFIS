"""Pydantic schemas for market data."""

from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class HistoricalPriceBase(BaseModel):
    """Base historical price fields."""
    date: date
    open: float = Field(..., gt=0)
    high: float = Field(..., gt=0)
    low: float = Field(..., gt=0)
    close: float = Field(..., gt=0)
    adj_close: Optional[float] = None
    volume: int = Field(..., ge=0)


class HistoricalPriceResponse(HistoricalPriceBase):
    """Schema for historical price API response."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    stock_id: int
    created_at: datetime


class PriceRangeRequest(BaseModel):
    """Request for historical prices within a date range."""
    ticker: str
    start_date: date
    end_date: Optional[date] = None
    limit: int = Field(default=252, le=2520)  # Default ~1 year of trading days


class PriceRangeResponse(BaseModel):
    """Response containing historical prices for a ticker."""
    ticker: str
    prices: List[HistoricalPriceResponse]
    count: int
    start_date: date
    end_date: date
