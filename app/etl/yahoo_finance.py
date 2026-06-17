"""Yahoo Finance ETL pipeline.

Ingests historical prices, company info, and earnings data from Yahoo Finance
via the yfinance library with incremental loading and upsert-based deduplication.
"""

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests
import yfinance as yf
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.database import get_standalone_session
from app.etl.base import BaseETLPipeline
from app.etl.validators import validate_price_records
from app.models.market_data import HistoricalPrice
from app.models.stock import Company, Stock

logger = logging.getLogger(__name__)


class YahooFinancePipeline(BaseETLPipeline):
    """ETL pipeline for Yahoo Finance data.

    Features:
        - Incremental price ingestion (only fetches data after last known date)
        - Company info upsert (creates company + stock records if missing)
        - Earnings data extraction
        - OHLCV data validation
        - Upsert-based deduplication via ON CONFLICT
    """

    def __init__(self):
        super().__init__("yahoo_finance")
        self.tickers = settings.tickers_list

    async def get_watermark(self, ticker: Optional[str] = None) -> Optional[str]:
        """Get the most recent price date across all tracked stocks or a specific ticker."""
        try:
            async with get_standalone_session() as session:
                query = select(HistoricalPrice.date)
                if ticker:
                    query = (
                        query.join(Stock, HistoricalPrice.stock_id == Stock.id)
                        .join(Company, Stock.company_id == Company.id)
                        .where(Company.ticker == ticker)
                    )
                query = query.order_by(HistoricalPrice.date.desc()).limit(1)
                result = await session.execute(query)
                row = result.scalar_one_or_none()
                if row:
                    return row.isoformat()
        except Exception as e:
            self.logger.warning(f"Failed to get watermark: {e}")
        return None

    async def extract(self, **kwargs) -> Dict[str, Any]:
        """Extract data from Yahoo Finance for all configured tickers.

        Returns:
            Dict mapping ticker -> {info, history, earnings} data.
        """
        tickers = kwargs.get("tickers", self.tickers)
        extracted: Dict[str, Any] = {}

        for ticker_symbol in tickers:
            try:
                watermark = await self.get_watermark(ticker_symbol)

                # Determine start date for incremental fetch
                if watermark:
                    start_date = (date.fromisoformat(watermark) + timedelta(days=1)).isoformat()
                else:
                    start_date = (date.today() - timedelta(days=365 * 2)).isoformat()

                end_date = date.today().isoformat()

                self.logger.info(
                    f"Extracting Yahoo Finance data for {ticker_symbol} "
                    f"from {start_date} to {end_date}"
                )

                session = requests.Session()
                session.headers.update({
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36'
                })

                ticker = yf.Ticker(ticker_symbol, session=session)

                # Fetch company info
                info = ticker.info or {}

                # Fetch historical prices
                history = ticker.history(start=start_date, end=end_date, auto_adjust=False)

                # Fetch earnings
                try:
                    earnings = ticker.quarterly_financials
                except Exception:
                    earnings = pd.DataFrame()

                extracted[ticker_symbol] = {
                    "info": info,
                    "history": history,
                    "earnings": earnings,
                }

                self.logger.debug(
                    f"[{ticker_symbol}] Extracted {len(history)} price records"
                )

            except Exception as e:
                self.logger.error(f"[{ticker_symbol}] Extraction failed: {e}")
                extracted[ticker_symbol] = {
                    "info": {},
                    "history": pd.DataFrame(),
                    "earnings": pd.DataFrame(),
                    "error": str(e),
                }

        return extracted

    async def validate(self, data: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
        """Validate extracted data for all tickers.

        Returns:
            Tuple of (validated_data, warnings)
        """
        warnings: List[str] = []
        validated: Dict[str, Any] = {}

        for ticker, ticker_data in data.items():
            if "error" in ticker_data:
                warnings.append(f"[{ticker}] Skipped: {ticker_data['error']}")
                continue

            history = ticker_data.get("history", pd.DataFrame())
            if history.empty:
                warnings.append(f"[{ticker}] No price data")
                validated[ticker] = ticker_data
                continue

            # Convert DataFrame rows to dicts for validation
            price_records = []
            for idx, row in history.iterrows():
                price_records.append({
                    "date": idx.date() if hasattr(idx, "date") else idx,
                    "open": float(row.get("Open", 0)),
                    "high": float(row.get("High", 0)),
                    "low": float(row.get("Low", 0)),
                    "close": float(row.get("Close", 0)),
                    "adj_close": float(row.get("Adj Close", 0)) if "Adj Close" in row else None,
                    "volume": int(row.get("Volume", 0)),
                })

            valid_records, price_warnings = validate_price_records(price_records)
            warnings.extend([f"[{ticker}] {w}" for w in price_warnings])

            validated[ticker] = {
                "info": ticker_data["info"],
                "prices": valid_records,
                "earnings": ticker_data.get("earnings", pd.DataFrame()),
            }

        return validated, warnings

    async def transform(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Transform validated data into database-ready format.

        Returns:
            Dict mapping ticker -> {company_data, price_records, earnings_records}
        """
        transformed: Dict[str, Any] = {}

        for ticker, ticker_data in data.items():
            info = ticker_data.get("info", {})

            company_data = {
                "name": info.get("longName") or info.get("shortName") or ticker,
                "ticker": ticker,
                "sector": info.get("sector"),
                "industry": info.get("industry"),
                "market_cap": info.get("marketCap"),
                "description": info.get("longBusinessSummary"),
                "country": info.get("country"),
                "website": info.get("website"),
                "employees": info.get("fullTimeEmployees"),
            }

            stock_data = {
                "exchange": info.get("exchange", "UNKNOWN"),
                "currency": info.get("currency", "USD"),
                "is_active": True,
            }

            transformed[ticker] = {
                "company": company_data,
                "stock": stock_data,
                "prices": ticker_data.get("prices", []),
            }

        return transformed

    async def load(self, data: Dict[str, Any]) -> int:
        """Load transformed data into PostgreSQL with upsert semantics.

        Uses database transactions to ensure atomicity: either all data for a ticker
        is loaded successfully, or the entire ticker batch is rolled back on error.

        Returns:
            Total number of price records loaded.
        """
        total_loaded = 0

        async with get_standalone_session() as session:
            for ticker, ticker_data in data.items():
                try:
                    # ✅ FIXED: Wrap entire ticker load in a transaction
                    # If any step fails, everything for this ticker is rolled back
                    async with session.begin_nested():  # Savepoint for per-ticker rollback
                        # --- Upsert Company ---
                        company_data = ticker_data["company"]
                        stmt = pg_insert(Company).values(**company_data)
                        stmt = stmt.on_conflict_do_update(
                            index_elements=["ticker"],
                            set_={
                                "name": stmt.excluded.name,
                                "sector": stmt.excluded.sector,
                                "industry": stmt.excluded.industry,
                                "market_cap": stmt.excluded.market_cap,
                                "description": stmt.excluded.description,
                                "country": stmt.excluded.country,
                                "website": stmt.excluded.website,
                                "employees": stmt.excluded.employees,
                            },
                        )
                        await session.execute(stmt)

                        # Get company ID
                        result = await session.execute(
                            select(Company.id).where(Company.ticker == ticker)
                        )
                        company_id = result.scalar_one()

                        # --- Upsert Stock ---
                        stock_data = ticker_data["stock"]
                        stock_data["company_id"] = company_id
                        stmt = pg_insert(Stock).values(**stock_data)
                        stmt = stmt.on_conflict_do_update(
                            constraint="uq_stock_company_exchange",
                            set_={
                                "currency": stmt.excluded.currency,
                                "is_active": stmt.excluded.is_active,
                            },
                        )
                        await session.execute(stmt)

                        # Get stock ID
                        result = await session.execute(
                            select(Stock.id).where(
                                Stock.company_id == company_id,
                                Stock.exchange == stock_data["exchange"],
                            )
                        )
                        stock_id = result.scalar_one()

                        # --- Upsert Prices ---
                        prices = ticker_data.get("prices", [])
                        if prices:
                            for price in prices:
                                price["stock_id"] = stock_id
                                stmt = pg_insert(HistoricalPrice).values(**price)
                                stmt = stmt.on_conflict_do_update(
                                    constraint="uq_historical_price_stock_date",
                                    set_={
                                        "open": stmt.excluded.open,
                                        "high": stmt.excluded.high,
                                        "low": stmt.excluded.low,
                                        "close": stmt.excluded.close,
                                        "adj_close": stmt.excluded.adj_close,
                                        "volume": stmt.excluded.volume,
                                    },
                                )
                                await session.execute(stmt)

                            total_loaded += len(prices)
                            self.logger.info(f"[{ticker}] Loaded {len(prices)} price records")

                except Exception as e:
                    self.logger.error(f"[{ticker}] Load failed: {e}")
                    # Savepoint rolled back automatically on exception
                    # Continue with other tickers

        return total_loaded


# Singleton instance
yahoo_finance_pipeline = YahooFinancePipeline()
