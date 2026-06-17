"""Historical price data model."""

from datetime import date
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base, TimestampMixin


class HistoricalPrice(Base, TimestampMixin):
    """Daily OHLCV price data for a stock.

    Supports upsert-based ingestion via unique constraint on (stock_id, date).
    Indexed for fast date-range queries per stock.
    """

    __tablename__ = "historical_prices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    open: Mapped[float] = mapped_column(Float, nullable=False)
    high: Mapped[float] = mapped_column(Float, nullable=False)
    low: Mapped[float] = mapped_column(Float, nullable=False)
    close: Mapped[float] = mapped_column(Float, nullable=False)
    adj_close: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    volume: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)

    # Relationship
    stock: Mapped["Stock"] = relationship("Stock", back_populates="historical_prices")

    __table_args__ = (
        UniqueConstraint("stock_id", "date", name="uq_historical_price_stock_date"),
        Index("ix_historical_prices_stock_date", "stock_id", "date"),
        Index("ix_historical_prices_date", "date"),
    )

    def __repr__(self) -> str:
        return (
            f"<HistoricalPrice(stock_id={self.stock_id}, date={self.date}, "
            f"close={self.close}, volume={self.volume})>"
        )
