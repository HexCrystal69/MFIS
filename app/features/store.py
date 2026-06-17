"""Feature store interface.

Central orchestrator that coordinates feature computation across all
feature groups (technical, sentiment, volatility, fundamental) and
manages persistence to the database and Redis cache.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
from sqlalchemy import select, and_
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.database import get_standalone_session
from app.etl.base import ETLResult
from app.models.market_data import HistoricalPrice
from app.models.metrics import FinancialMetric
from app.models.stock import Company, Stock
from app.features.technical import get_latest_technical_features
from app.features.sentiment import compute_sentiment_features
from app.features.volatility import compute_volatility_features
from app.features.fundamental import compute_fundamental_features
from app.monitoring.metrics import feature_computation_duration

import time

logger = logging.getLogger(__name__)


class FeatureStore:
    """Central feature store for computing, persisting, and retrieving features.

    Supports four feature groups:
        - technical: SMA, EMA, RSI, MACD, Bollinger, etc.
        - sentiment: Rolling sentiment averages, momentum, news volume
        - volatility: Realized vol, Parkinson, Garman-Klass, ATR
        - fundamental: P/E, margins, growth rates, leverage ratios
    """

    FEATURE_GROUPS = ["technical", "sentiment", "volatility", "fundamental"]

    async def compute_features(
        self,
        ticker: str,
        groups: Optional[List[str]] = None,
    ) -> Dict[str, Dict[str, Optional[float]]]:
        """Compute features for a ticker across specified groups.

        Args:
            ticker: Stock ticker symbol.
            groups: Feature groups to compute. None = all groups.

        Returns:
            Dict mapping group names to feature dicts.
        """
        if groups is None:
            groups = self.FEATURE_GROUPS

        results: Dict[str, Dict[str, Optional[float]]] = {}
        now = datetime.now(timezone.utc)

        for group in groups:
            start = time.monotonic()
            try:
                if group == "technical":
                    features = await self._compute_technical(ticker)
                elif group == "sentiment":
                    features = await compute_sentiment_features(ticker)
                elif group == "volatility":
                    features = await self._compute_volatility(ticker)
                elif group == "fundamental":
                    features = await compute_fundamental_features(ticker)
                else:
                    logger.warning(f"Unknown feature group: {group}")
                    continue

                results[group] = features

                # Persist features to financial_metrics table
                await self._persist_features(ticker, group, features, now)

                elapsed = time.monotonic() - start
                feature_computation_duration.labels(feature_group=group).observe(elapsed)
                logger.info(
                    f"[{ticker}] Computed {len(features)} {group} features in {elapsed:.2f}s"
                )

            except Exception as e:
                logger.error(f"[{ticker}] Failed to compute {group} features: {e}")
                results[group] = {}

        return results

    async def _compute_technical(self, ticker: str) -> Dict[str, Optional[float]]:
        """Fetch price data and compute technical indicators."""
        async with get_standalone_session() as session:
            # Get stock ID
            result = await session.execute(
                select(Stock.id)
                .join(Company, Stock.company_id == Company.id)
                .where(Company.ticker == ticker)
                .limit(1)
            )
            stock_id = result.scalar_one_or_none()

            if not stock_id:
                logger.warning(f"[{ticker}] Stock not found for technical features")
                return {}

            # Fetch last 300 trading days of prices
            result = await session.execute(
                select(HistoricalPrice)
                .where(HistoricalPrice.stock_id == stock_id)
                .order_by(HistoricalPrice.date.desc())
                .limit(300)
            )
            prices = result.scalars().all()

            if not prices:
                return {}

            # Convert to DataFrame
            df = pd.DataFrame([{
                "date": p.date,
                "open": p.open,
                "high": p.high,
                "low": p.low,
                "close": p.close,
                "volume": p.volume,
            } for p in prices])

            return get_latest_technical_features(df)

    async def _compute_volatility(self, ticker: str) -> Dict[str, Optional[float]]:
        """Fetch price data and compute volatility features."""
        async with get_standalone_session() as session:
            result = await session.execute(
                select(Stock.id)
                .join(Company, Stock.company_id == Company.id)
                .where(Company.ticker == ticker)
                .limit(1)
            )
            stock_id = result.scalar_one_or_none()

            if not stock_id:
                return {}

            result = await session.execute(
                select(HistoricalPrice)
                .where(HistoricalPrice.stock_id == stock_id)
                .order_by(HistoricalPrice.date.desc())
                .limit(300)
            )
            prices = result.scalars().all()

            if not prices:
                return {}

            df = pd.DataFrame([{
                "date": p.date,
                "open": p.open,
                "high": p.high,
                "low": p.low,
                "close": p.close,
                "volume": p.volume,
            } for p in prices])

            return compute_volatility_features(df)

    async def _persist_features(
        self,
        ticker: str,
        category: str,
        features: Dict[str, Optional[float]],
        timestamp: datetime,
    ) -> None:
        """Persist computed features to the financial_metrics table.

        Uses upsert on (company_id, metric_name, period) for idempotency.
        """
        async with get_standalone_session() as session:
            result = await session.execute(
                select(Company.id).where(Company.ticker == ticker)
            )
            company_id = result.scalar_one_or_none()

            if not company_id:
                return

            period = timestamp.strftime("%Y-%m-%d")

            for metric_name, value in features.items():
                if value is None:
                    continue

                stmt = pg_insert(FinancialMetric).values(
                    company_id=company_id,
                    metric_name=metric_name,
                    metric_value=value,
                    period=period,
                    metric_category=category,
                    calculated_at=timestamp,
                )
                stmt = stmt.on_conflict_do_update(
                    constraint="uq_financial_metric_company_name_period",
                    set_={
                        "metric_value": stmt.excluded.metric_value,
                        "metric_category": stmt.excluded.metric_category,
                        "calculated_at": stmt.excluded.calculated_at,
                    },
                )
                await session.execute(stmt)

    async def get_features(
        self,
        ticker: str,
        groups: Optional[List[str]] = None,
    ) -> Dict[str, Dict[str, Optional[float]]]:
        """Retrieve the most recently computed features from the database.

        Args:
            ticker: Stock ticker symbol.
            groups: Feature groups to retrieve. None = all groups.

        Returns:
            Dict mapping group names to feature dicts.
        """
        if groups is None:
            groups = self.FEATURE_GROUPS

        results: Dict[str, Dict[str, Optional[float]]] = {}

        async with get_standalone_session() as session:
            result = await session.execute(
                select(Company.id).where(Company.ticker == ticker)
            )
            company_id = result.scalar_one_or_none()

            if not company_id:
                return results

            for group in groups:
                # Get the latest period for this group
                result = await session.execute(
                    select(FinancialMetric)
                    .where(
                        and_(
                            FinancialMetric.company_id == company_id,
                            FinancialMetric.metric_category == group,
                        )
                    )
                    .order_by(FinancialMetric.calculated_at.desc())
                    .limit(100)
                )
                metrics = result.scalars().all()

                if metrics:
                    # Group by the latest period
                    latest_period = metrics[0].period
                    features = {}
                    for m in metrics:
                        if m.period == latest_period:
                            features[m.metric_name] = m.metric_value
                    results[group] = features
                else:
                    results[group] = {}

        return results

    async def compute_all_features(self) -> ETLResult:
        """Compute features for all tracked tickers.

        Called by the scheduler as a periodic job.

        Returns:
            ETLResult with computation statistics.
        """
        result = ETLResult("feature_computation")
        tickers = settings.tickers_list

        logger.info(f"Computing features for {len(tickers)} tickers")

        for ticker in tickers:
            try:
                features = await self.compute_features(ticker)
                total_features = sum(len(f) for f in features.values())
                result.records_loaded += total_features
                result.records_extracted += 1
                logger.info(f"[{ticker}] Computed {total_features} features")
            except Exception as e:
                logger.error(f"[{ticker}] Feature computation failed: {e}")
                result.records_failed += 1
                result.errors.append({"ticker": ticker, "error": str(e)})

        result.mark_complete()
        return result


# Singleton instance
feature_store = FeatureStore()
