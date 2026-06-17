"""Feature store API routes."""

import logging
from typing import List, Optional

from fastapi import APIRouter, Query, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_session
from app.cache.layer import CacheCategory, cache_layer
from app.features.store import feature_store

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/features", tags=["features"])


@router.get("/{ticker}")
async def get_features(
    ticker: str,
    groups: Optional[str] = Query(
        None,
        description="Comma-separated feature groups: technical,sentiment,volatility,fundamental",
    ),
    recompute: bool = Query(False, description="Force recomputation of features"),
    db: AsyncSession = Depends(get_session),
):
    """Get computed features for a ticker.

    Returns features from all groups or specified groups. By default,
    retrieves cached/stored features. Set recompute=True to force fresh computation.
    """
    ticker = ticker.upper()

    # Parse groups
    group_list = None
    if groups:
        group_list = [g.strip() for g in groups.split(",")]
        valid_groups = feature_store.FEATURE_GROUPS
        invalid = [g for g in group_list if g not in valid_groups]
        if invalid:
            return {
                "error": f"Invalid feature groups: {invalid}. Valid: {valid_groups}",
            }

    # Check cache (unless recompute requested)
    if not recompute:
        cache_key = f"{ticker}:{groups or 'all'}"
        cached = await cache_layer.get(CacheCategory.FEATURES, cache_key)
        if cached:
            return cached

    # Ensure ticker data exists
    from app.services.ingestion import ensure_ticker_data
    await ensure_ticker_data(ticker, db)

    # Compute or retrieve features
    if recompute:
        features = await feature_store.compute_features(ticker, group_list)
    else:
        features = await feature_store.get_features(ticker, group_list)

        # If no stored features, compute them
        if not any(features.values()):
            features = await feature_store.compute_features(ticker, group_list)

    response = {
        "ticker": ticker,
        "features": features,
        "groups": list(features.keys()),
        "total_features": sum(len(f) for f in features.values()),
    }

    # Cache
    cache_key = f"{ticker}:{groups or 'all'}"
    await cache_layer.set(CacheCategory.FEATURES, cache_key, data=response)

    return response


@router.get("/{ticker}/{group}")
async def get_feature_group(
    ticker: str,
    group: str,
    recompute: bool = Query(False, description="Force recomputation"),
    db: AsyncSession = Depends(get_session),
):
    """Get features for a specific group and ticker.

    Groups: technical, sentiment, volatility, fundamental
    """
    ticker = ticker.upper()

    if group not in feature_store.FEATURE_GROUPS:
        return {
            "error": f"Invalid group: {group}. Valid: {feature_store.FEATURE_GROUPS}",
        }

    # Check cache
    if not recompute:
        cached = await cache_layer.get(CacheCategory.FEATURES, ticker, group)
        if cached:
            return cached

    # Ensure ticker data exists
    from app.services.ingestion import ensure_ticker_data
    await ensure_ticker_data(ticker, db)

    # Compute
    if recompute:
        features = await feature_store.compute_features(ticker, [group])
    else:
        features = await feature_store.get_features(ticker, [group])
        if not features.get(group):
            features = await feature_store.compute_features(ticker, [group])

    response = {
        "ticker": ticker,
        "group": group,
        "features": features.get(group, {}),
        "feature_count": len(features.get(group, {})),
    }

    await cache_layer.set(CacheCategory.FEATURES, ticker, group, data=response)
    return response


@router.post("/compute")
async def compute_all_features():
    """Trigger feature computation for all tracked tickers.

    This runs the full feature computation pipeline across all tickers
    and all feature groups.
    """
    result = await feature_store.compute_all_features()
    return result.to_dict()
