"""Pydantic schemas for stock and company data."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class CompanyBase(BaseModel):
    """Base company fields."""
    name: str
    ticker: str = Field(..., max_length=20)
    sector: Optional[str] = None
    industry: Optional[str] = None
    market_cap: Optional[float] = None
    cik_number: Optional[str] = None
    description: Optional[str] = None
    country: Optional[str] = None
    website: Optional[str] = None
    employees: Optional[int] = None


class CompanyCreate(CompanyBase):
    """Schema for creating a company."""
    pass


class CompanyResponse(CompanyBase):
    """Schema for company API response."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class StockBase(BaseModel):
    """Base stock fields."""
    exchange: str = "NYSE"
    currency: str = "USD"
    is_active: bool = True


class StockResponse(StockBase):
    """Schema for stock API response."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    last_trade_price: Optional[float] = None
    last_trade_date: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class StockDetailResponse(BaseModel):
    """Full stock detail including company info."""
    model_config = ConfigDict(from_attributes=True)

    stock: StockResponse
    company: CompanyResponse
    latest_price: Optional[float] = None
    price_change_pct: Optional[float] = None


class StockListResponse(BaseModel):
    """Response for listing stocks."""
    stocks: List[StockDetailResponse]
    total: int
