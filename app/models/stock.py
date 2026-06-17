"""Company and Stock models."""

from datetime import datetime
from typing import Optional, List

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base, TimestampMixin


class Company(Base, TimestampMixin):
    """Company master data.

    Stores fundamental company information. Each company has a unique ticker symbol.
    """

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    ticker: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)
    sector: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    industry: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    market_cap: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cik_number: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    country: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    website: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    employees: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Relationships
    stocks: Mapped[List["Stock"]] = relationship("Stock", back_populates="company", lazy="selectin")
    earnings_reports: Mapped[List["EarningsReport"]] = relationship(
        "EarningsReport", back_populates="company", lazy="selectin"
    )
    financial_metrics: Mapped[List["FinancialMetric"]] = relationship(
        "FinancialMetric", back_populates="company", lazy="selectin"
    )
    risk_scores: Mapped[List["RiskScore"]] = relationship(
        "RiskScore", back_populates="company", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_companies_sector", "sector"),
        Index("ix_companies_industry", "industry"),
    )

    def __repr__(self) -> str:
        return f"<Company(id={self.id}, ticker='{self.ticker}', name='{self.name}')>"


class Stock(Base, TimestampMixin):
    """Stock listing tied to a company and exchange.

    Tracks which exchanges a company's stock is listed on and its active status.
    """

    __tablename__ = "stocks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    exchange: Mapped[str] = mapped_column(String(50), nullable=False, default="NYSE")
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="USD")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_trade_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    last_trade_date: Mapped[Optional[datetime]] = mapped_column(nullable=True)

    # Relationships
    company: Mapped["Company"] = relationship("Company", back_populates="stocks")
    historical_prices: Mapped[List["HistoricalPrice"]] = relationship(
        "HistoricalPrice", back_populates="stock", lazy="selectin"
    )
    predictions: Mapped[List["Prediction"]] = relationship(
        "Prediction", back_populates="stock", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("company_id", "exchange", name="uq_stock_company_exchange"),
        Index("ix_stocks_company_id", "company_id"),
    )

    def __repr__(self) -> str:
        return f"<Stock(id={self.id}, company_id={self.company_id}, exchange='{self.exchange}')>"
