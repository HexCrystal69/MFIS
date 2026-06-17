"""Earnings report model."""

from datetime import date
from typing import Optional

from sqlalchemy import (
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base, TimestampMixin


class EarningsReport(Base, TimestampMixin):
    """Quarterly and annual earnings reports.

    Deduplicated by (company_id, fiscal_year, fiscal_quarter).
    Stores core financial metrics from earnings releases and SEC filings.
    """

    __tablename__ = "earnings_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False)
    fiscal_quarter: Mapped[int] = mapped_column(Integer, nullable=False)
    report_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    revenue: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    net_income: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    eps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    eps_estimated: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    revenue_estimated: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    gross_profit: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    operating_income: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ebitda: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_assets: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_liabilities: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_equity: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cash_and_equivalents: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_debt: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    filing_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)  # 10-K, 10-Q
    source: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    raw_data: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True, default=dict)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationship
    company: Mapped["Company"] = relationship("Company", back_populates="earnings_reports")

    __table_args__ = (
        UniqueConstraint(
            "company_id", "fiscal_year", "fiscal_quarter",
            name="uq_earnings_company_year_quarter",
        ),
        Index("ix_earnings_reports_company_id", "company_id"),
        Index("ix_earnings_reports_report_date", "report_date"),
    )

    def __repr__(self) -> str:
        return (
            f"<EarningsReport(company_id={self.company_id}, "
            f"FY{self.fiscal_year}Q{self.fiscal_quarter}, eps={self.eps})>"
        )
