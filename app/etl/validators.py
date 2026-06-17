"""Data validation utilities for ETL pipelines.

Provides Pydantic-based validators for each entity type with:
- Type checking and coercion
- Range validation
- Required field enforcement
- Cross-field constraints
- Structured validation reports
"""

import logging
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field, field_validator, model_validator

logger = logging.getLogger(__name__)


class ValidationResult:
    """Structured validation report."""

    def __init__(self):
        self.valid_records: List[Any] = []
        self.invalid_records: List[Dict[str, Any]] = []
        self.warnings: List[str] = []

    @property
    def total_valid(self) -> int:
        return len(self.valid_records)

    @property
    def total_invalid(self) -> int:
        return len(self.invalid_records)

    def add_valid(self, record: Any) -> None:
        self.valid_records.append(record)

    def add_invalid(self, record: Any, errors: List[str]) -> None:
        self.invalid_records.append({"record": record, "errors": errors})

    def add_warning(self, message: str) -> None:
        self.warnings.append(message)


# ---- Validators for each entity type ----

class PriceRecordValidator(BaseModel):
    """Validates a single OHLCV price record."""

    date: date
    open: float = Field(..., gt=0, description="Opening price must be positive")
    high: float = Field(..., gt=0, description="High price must be positive")
    low: float = Field(..., gt=0, description="Low price must be positive")
    close: float = Field(..., gt=0, description="Close price must be positive")
    adj_close: Optional[float] = None
    volume: int = Field(..., ge=0, description="Volume must be non-negative")

    @model_validator(mode="after")
    def validate_ohlc_consistency(self) -> "PriceRecordValidator":
        """Ensure OHLC values are logically consistent."""
        if self.high < self.low:
            raise ValueError(f"High ({self.high}) must be >= Low ({self.low})")
        if self.close > self.high * 1.001:  # Small tolerance for rounding
            raise ValueError(f"Close ({self.close}) should not exceed High ({self.high})")
        if self.close < self.low * 0.999:
            raise ValueError(f"Close ({self.close}) should not be below Low ({self.low})")
        if self.open > self.high * 1.001:
            raise ValueError(f"Open ({self.open}) should not exceed High ({self.high})")
        if self.open < self.low * 0.999:
            raise ValueError(f"Open ({self.open}) should not be below Low ({self.low})")
        return self


class CompanyRecordValidator(BaseModel):
    """Validates company master data."""

    name: str = Field(..., min_length=1, max_length=255)
    ticker: str = Field(..., min_length=1, max_length=20)
    sector: Optional[str] = None
    industry: Optional[str] = None
    market_cap: Optional[float] = Field(None, ge=0)
    cik_number: Optional[str] = None
    country: Optional[str] = None

    @field_validator("ticker")
    @classmethod
    def normalize_ticker(cls, v: str) -> str:
        import re
        v = v.upper().strip()
        if not re.match(r"^[A-Z0-9.\-]+$", v):
            raise ValueError(f"Ticker '{v}' contains invalid characters")
        return v


class NewsRecordValidator(BaseModel):
    """Validates a news article record."""

    title: str = Field(..., min_length=1, max_length=1000)
    source: str = Field(..., min_length=1, max_length=200)
    url: str = Field(..., min_length=10, max_length=2000)
    published_at: Optional[datetime] = None
    content: Optional[str] = None
    summary: Optional[str] = None
    author: Optional[str] = None
    tickers: Optional[List[str]] = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://")
        return v

    @field_validator("content")
    @classmethod
    def validate_content_length(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and len(v) < 20:
            raise ValueError("Content too short (< 20 chars), likely incomplete")
        return v


class EarningsRecordValidator(BaseModel):
    """Validates an earnings report record."""

    fiscal_year: int = Field(..., ge=1900, le=2100)
    fiscal_quarter: int = Field(..., ge=1, le=4)
    report_date: Optional[date] = None
    revenue: Optional[float] = None
    net_income: Optional[float] = None
    eps: Optional[float] = None
    eps_estimated: Optional[float] = None

    @model_validator(mode="after")
    def validate_has_some_data(self) -> "EarningsRecordValidator":
        """Ensure at least one financial field is populated."""
        if all(
            v is None
            for v in [self.revenue, self.net_income, self.eps]
        ):
            raise ValueError("At least one of revenue, net_income, or eps must be provided")
        return self


class SentimentRecordValidator(BaseModel):
    """Validates a sentiment score record."""

    source_type: str = Field(..., min_length=1)
    source_id: int = Field(..., gt=0)
    ticker: str = Field(..., min_length=1, max_length=20)
    score: float = Field(..., ge=-1.0, le=1.0)
    magnitude: Optional[float] = Field(None, ge=0.0, le=1.0)


# ---- Bulk validation functions ----

def validate_price_records(
    records: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Validate a batch of price records.

    Returns:
        Tuple of (valid_records_as_dicts, warning_messages)
    """
    result = ValidationResult()

    for i, record in enumerate(records):
        try:
            validated = PriceRecordValidator(**record)
            result.add_valid(validated.model_dump())
        except Exception as e:
            result.add_invalid(record, [str(e)])
            result.add_warning(f"Record {i}: {e}")

    if result.total_invalid > 0:
        logger.warning(
            f"Price validation: {result.total_valid} valid, "
            f"{result.total_invalid} invalid out of {len(records)}"
        )

    return result.valid_records, result.warnings


def validate_news_records(
    records: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Validate a batch of news article records."""
    result = ValidationResult()

    for i, record in enumerate(records):
        try:
            validated = NewsRecordValidator(**record)
            result.add_valid(validated.model_dump())
        except Exception as e:
            result.add_invalid(record, [str(e)])
            result.add_warning(f"News record {i}: {e}")

    return result.valid_records, result.warnings


def validate_earnings_records(
    records: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Validate a batch of earnings report records."""
    result = ValidationResult()

    for i, record in enumerate(records):
        try:
            validated = EarningsRecordValidator(**record)
            result.add_valid(validated.model_dump())
        except Exception as e:
            result.add_invalid(record, [str(e)])
            result.add_warning(f"Earnings record {i}: {e}")

    return result.valid_records, result.warnings
