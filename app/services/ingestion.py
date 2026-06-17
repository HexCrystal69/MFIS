"""Dynamic Ticker Ingestion Service.

Checks if a ticker exists in PostgreSQL, and if not, automatically fetches
data from Yahoo Finance, computes features, trains forecasting engines,
evaluates risk scores, and caches results.
"""

import logging
import random
from datetime import date, datetime, timedelta, timezone
import pandas as pd
import yfinance as yf
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_standalone_session
from app.models.stock import Company, Stock
from app.models.market_data import HistoricalPrice
from app.models.risk import RiskScore
from app.models.prediction import Prediction
from app.models.news import NewsArticle
from app.models.earnings import EarningsReport
from app.etl.yahoo_finance import yahoo_finance_pipeline
from app.features.store import feature_store
from app.ai.forecasting import forecasting_engine
from app.ai.risk import risk_engine
from app.ai.rag import rag_engine
from app.seed_data import ALL_FEATURE_COLUMNS

logger = logging.getLogger(__name__)


def is_data_stale(ticker: str, latest_date: date) -> bool:
    """Helper to check if price data is stale for weekends/weekdays/crypto."""
    today = date.today()
    delta_days = (today - latest_date).days
    
    # Cryptocurrencies trade 24/7
    if ticker.endswith("-USD") or "-USD" in ticker:
        return delta_days > 1
        
    # Standard assets close on weekends
    weekday = today.weekday()  # 0 is Monday, 5 is Saturday, 6 is Sunday
    if weekday == 0:  # Monday
        return delta_days > 3  # stale if older than Friday
    elif weekday == 6:  # Sunday
        return delta_days > 2  # stale if older than Friday
    elif weekday == 5:  # Saturday
        return delta_days > 1  # stale if older than Friday
    else:
        return delta_days > 1  # stale if older than yesterday



async def ensure_ticker_data(ticker: str, db: AsyncSession) -> bool:
    """Ensure stock/company data exists in the database for the given ticker.

    If not, or if stale, fetch from Yahoo Finance, compute features, train predictive models,
    and save outputs in PostgreSQL.
    """
    ticker = ticker.upper()

    # 1. Check if Company exists and has prices
    result = await db.execute(select(Company).where(Company.ticker == ticker))
    company = result.scalar_one_or_none()

    if company:
        # Check if we have historical prices
        result = await db.execute(
            select(Stock.id).where(Stock.company_id == company.id).limit(1)
        )
        stock_id = result.scalar_one_or_none()
        if stock_id:
            # Query latest price date to check staleness
            latest_price_res = await db.execute(
                select(HistoricalPrice.date)
                .where(HistoricalPrice.stock_id == stock_id)
                .order_by(HistoricalPrice.date.desc())
                .limit(1)
            )
            latest_date = latest_price_res.scalar_one_or_none()

            if latest_date:
                price_count_res = await db.execute(
                    select(func.count(HistoricalPrice.id)).where(HistoricalPrice.stock_id == stock_id)
                )
                price_count = price_count_res.scalar() or 0
                
                # If we have enough records AND it is not stale, use it!
                if price_count >= 10 and not is_data_stale(ticker, latest_date):
                    logger.info(f"Ticker '{ticker}' data is recent. Using cached DB data.")
                    return True

    logger.info(f"Ticker '{ticker}' not found, lacks sufficient data, or is stale. Running dynamic ingestion...")

    # 2. ✅ FIXED: Run Yahoo Finance ETL pipeline - no fallback to synthetic data
    try:
        etl_result = await yahoo_finance_pipeline.run(tickers=[ticker])
        if etl_result.records_loaded == 0:
            logger.error(f"Yahoo Finance ETL pipeline could not load data for {ticker}. Data source may be unavailable.")
            return False
    except Exception as e:
        logger.error(f"Failed to run Yahoo Finance pipeline for {ticker}: {e}. Real data unavailable.")
        return False

    # Verify data was successfully loaded
    result = await db.execute(select(Company).where(Company.ticker == ticker))
    company = result.scalar_one_or_none()
    if not company:
        logger.error(f"Company for {ticker} not found in DB after ETL run.")
        return False

    result = await db.execute(select(Stock).where(Stock.company_id == company.id).limit(1))
    stock = result.scalar_one_or_none()
    if not stock:
        logger.error(f"Stock for {ticker} not found in DB after ETL run.")
        return False

    # 4. Compute Features in Feature Store (uses standalone session internally)
    # Note: Features are computed from REAL market data only
    try:
        await feature_store.compute_features(ticker)
        logger.info(f"Features computed successfully for {ticker}")
    except Exception as e:
        logger.error(f"Failed to compute features for {ticker}: {e}")
        # Features are optional - predictions/risk analysis can proceed without them

    # 5. Fetch historical prices from DB for training/forecasting
    result = await db.execute(
        select(HistoricalPrice)
        .where(HistoricalPrice.stock_id == stock.id)
        .order_by(HistoricalPrice.date.asc())
    )
    prices = result.scalars().all()

    if len(prices) < 10:
        logger.warning(f"Not enough prices ({len(prices)}) loaded to run AI pipelines for {ticker}")
        return True

    df_prices = pd.DataFrame([{
        "date": p.date,
        "open": p.open,
        "high": p.high,
        "low": p.low,
        "close": p.close,
        "volume": p.volume
    } for p in prices])

    # 6. Train LSTM model and generate price forecasts
    try:
        # Fast training parameters
        forecasting_engine.train_model(ticker, df_prices, epochs=3, batch_size=16)
        preds = forecasting_engine.forecast(ticker, df_prices)

        # Remove old predictions first
        from sqlalchemy import delete
        await db.execute(delete(Prediction).where(Prediction.stock_id == stock.id))

        for horizon, p_val in preds.items():
            horizon_days = int(horizon.split("_")[0])
            pred = Prediction(
                stock_id=stock.id,
                model_name="lstm_predictor",
                model_version="1.0.0",
                prediction_type="price",
                predicted_value=p_val,
                confidence=0.85,
                upper_bound=p_val * 1.05,
                lower_bound=p_val * 0.95,
                horizon_days=horizon_days,
                target_date=datetime.now() + timedelta(days=horizon_days),
                predicted_at=datetime.now(timezone.utc)
            )
            db.add(pred)
        logger.info(f"Price predictions generated and saved for {ticker}")
    except Exception as e:
        logger.error(f"Failed to run forecasting engine for {ticker}: {e}")

    # 7. Evaluate XGBoost Risk and save RiskScores
    try:
        features = await feature_store.get_features(ticker)
        flat_features = {}
        for group_features in features.values():
            flat_features.update(group_features)

        for col in ALL_FEATURE_COLUMNS:
            if col not in flat_features or flat_features[col] is None:
                flat_features[col] = 0.0

        df_eval = pd.DataFrame([flat_features])
        risk_results = risk_engine.evaluate_risk(df_eval)

        # Remove old risk scores first
        await db.execute(delete(RiskScore).where(RiskScore.company_id == company.id))

        if "error" in risk_results:
            logger.error(f"Failed to evaluate risk scores for {ticker}: {risk_results['error']}")
        else:
            for risk_name, risk_data in risk_results.items():
                risk_type = risk_name.split("_")[0]
                rs = RiskScore(
                    company_id=company.id,
                    risk_type=risk_type,
                    score=risk_data["score"] * 100.0,
                    risk_level=risk_data["level"],
                    factors=risk_data,
                    model_used="xgboost_v1",
                    confidence=0.9,
                    calculated_at=datetime.utcnow()
                )
                db.add(rs)
            logger.info(f"Risk scores generated and saved for {ticker}")
    except Exception as e:
        logger.error(f"Failed to evaluate risk scores for {ticker}: {e}")

    # 8. Fetch company news from yfinance and seed RAG
    try:
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        y_ticker = yf.Ticker(ticker)
        news_list = y_ticker.news or []
        rag_docs = []

        # Index company profile info into RAG first
        profile_text = (
            f"Company Profile: {company.name} ({ticker}). Sector: {company.sector or 'Global Markets'}. "
            f"Industry: {company.industry or 'Financial Services'}. Description: {company.description or 'No description available.'} "
            f"Country: {company.country or 'Global'}. Employees: {company.employees or 'N/A'}."
        )
        rag_docs.append({
            "id": f"profile_{company.id}",
            "text": profile_text,
            "metadata": {"type": "profile", "ticker": ticker}
        })

        for item in news_list:
            title = item.get("title")
            link = item.get("link")
            publisher = item.get("publisher", "Yahoo Finance")
            provider_pub_time = item.get("providerPublishTime")
            pub_date = None
            if provider_pub_time:
                pub_date = datetime.fromtimestamp(provider_pub_time, tz=timezone.utc)

            # Insert into database news articles
            stmt = pg_insert(NewsArticle).values(
                title=title,
                source=publisher,
                url=link,
                published_at=pub_date,
                content=title,
                summary=title,
                tickers=[ticker],
                language="en"
            ).on_conflict_do_nothing()
            
            await db.execute(stmt)

            rag_docs.append({
                "id": f"news_dyn_{ticker}_{provider_pub_time or random.randint(1000, 9999)}",
                "text": f"Title: {title}\nSource: {publisher}\nTicker: {ticker}",
                "metadata": {"type": "news", "tickers": [ticker], "url": link}
            })

        # Commit DB updates
        await db.commit()

        # Add docs to RAG engine index
        if rag_docs:
            rag_engine.add_documents(rag_docs)
            logger.info(f"Added {len(rag_docs)} RAG documents for {ticker}")

    except Exception as e:
        logger.error(f"Failed to fetch/save news or index RAG for {ticker}: {e}")
        await db.rollback()

    # Commit any remaining database insertions
    try:
        await db.commit()
    except Exception as e:
        logger.error(f"Final commit failed for {ticker} ingestion: {e}")
        await db.rollback()
        return False

    return True
