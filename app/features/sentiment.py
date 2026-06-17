"""Sentiment feature computation.

Computes sentiment features from news articles using a lexicon-based
sentiment analyzer. No external API required — uses a bundled financial
sentiment dictionary.
"""

import logging
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sqlalchemy import select, func, and_

from app.database import get_standalone_session
from app.models.news import NewsArticle
from app.models.sentiment import SentimentScore

logger = logging.getLogger(__name__)

# ---- Financial Sentiment Lexicon ----
# Curated word lists for financial context (Loughran-McDonald inspired)

POSITIVE_WORDS = {
    "accomplish", "achievement", "advance", "advantage", "beneficial",
    "boost", "breakthrough", "bullish", "confident", "dividend",
    "earn", "efficient", "enhance", "exceed", "excellent",
    "favorable", "gain", "good", "great", "grow",
    "growth", "highest", "improve", "improvement", "increase",
    "innovative", "leader", "leadership", "opportunity", "optimistic",
    "outperform", "positive", "premium", "profit", "profitable",
    "progress", "promising", "prosper", "rally", "record",
    "recovery", "revenue", "reward", "rise", "rising",
    "robust", "strong", "succeed", "success", "superior",
    "surge", "surpass", "upgrade", "upside", "upturn",
    "win", "winning",
}

NEGATIVE_WORDS = {
    "adverse", "bankruptcy", "bearish", "caution", "closure",
    "concern", "crisis", "cut", "damage", "danger",
    "debt", "decline", "decrease", "default", "deficit",
    "delay", "deteriorate", "disappointing", "disruption", "downturn",
    "drop", "fail", "failure", "fall", "fear",
    "fraud", "impair", "investigation", "lawsuit", "layoff",
    "liability", "liquidation", "litigation", "loss", "miss",
    "negative", "penalty", "plummet", "poor", "problem",
    "recession", "restructuring", "risk", "selloff", "shortage",
    "shrink", "slump", "struggle", "suspend", "threat",
    "trouble", "uncertainty", "underperform", "unfavorable", "volatile",
    "vulnerability", "warning", "weak", "weakness", "worse",
    "worst", "writeoff",
}

INTENSIFIERS = {"very", "extremely", "significantly", "dramatically", "sharply", "substantially"}
NEGATIONS = {"not", "no", "never", "neither", "nor", "hardly", "barely", "scarcely"}


def compute_sentiment_score(text: str) -> Dict[str, float]:
    """Compute sentiment score for a given text using financial lexicon.

    Args:
        text: Text to analyze.

    Returns:
        Dict with score (-1 to 1), magnitude (0 to 1), positive, negative, neutral scores.
    """
    if not text:
        return {
            "score": 0.0,
            "magnitude": 0.0,
            "positive_score": 0.0,
            "negative_score": 0.0,
            "neutral_score": 1.0,
        }

    words = re.findall(r"\b[a-z]+\b", text.lower())
    total_words = len(words) if words else 1

    positive_count = 0
    negative_count = 0
    neutral_count = 0

    i = 0
    while i < len(words):
        word = words[i]

        # Check for negation in previous 3 words
        is_negated = False
        for j in range(max(0, i - 3), i):
            if words[j] in NEGATIONS:
                is_negated = True
                break

        # Check for intensifier in previous 2 words
        is_intensified = False
        for j in range(max(0, i - 2), i):
            if words[j] in INTENSIFIERS:
                is_intensified = True
                break

        weight = 1.5 if is_intensified else 1.0

        if word in POSITIVE_WORDS:
            if is_negated:
                negative_count += weight
            else:
                positive_count += weight
        elif word in NEGATIVE_WORDS:
            if is_negated:
                positive_count += weight
            else:
                negative_count += weight
        else:
            neutral_count += 1

        i += 1

    # Compute scores
    sentiment_total = positive_count + negative_count
    if sentiment_total == 0:
        return {
            "score": 0.0,
            "magnitude": 0.0,
            "positive_score": 0.0,
            "negative_score": 0.0,
            "neutral_score": 1.0,
        }

    raw_score = (positive_count - negative_count) / sentiment_total
    magnitude = min(sentiment_total / total_words, 1.0)

    positive_score = positive_count / total_words
    negative_score = negative_count / total_words
    neutral_score = max(0, 1.0 - positive_score - negative_score)

    return {
        "score": round(max(-1.0, min(1.0, raw_score)), 4),
        "magnitude": round(magnitude, 4),
        "positive_score": round(positive_score, 4),
        "negative_score": round(negative_score, 4),
        "neutral_score": round(neutral_score, 4),
    }


async def compute_sentiment_features(
    ticker: str,
    window_days: List[int] = None,
) -> Dict[str, Optional[float]]:
    """Compute rolling sentiment features for a ticker.

    Features:
        - avg_sentiment_{window}d: Rolling average sentiment score
        - sentiment_momentum_{window}d: Rate of change of sentiment
        - news_volume_{window}d: Number of articles in the window
        - news_volume_zscore: Z-score of recent news volume vs. 30d avg
        - max_sentiment_{window}d / min_sentiment_{window}d

    Args:
        ticker: Stock ticker symbol.
        window_days: List of rolling window sizes in days.

    Returns:
        Dict mapping feature names to values.
    """
    if window_days is None:
        window_days = [7, 14, 30]

    features: Dict[str, Optional[float]] = {}
    now = datetime.now(timezone.utc)

    async with get_standalone_session() as session:
        # Fetch sentiment scores for this ticker
        max_window = max(window_days) * 2  # Extra data for momentum calc

        result = await session.execute(
            select(SentimentScore)
            .where(
                and_(
                    SentimentScore.ticker == ticker,
                    SentimentScore.created_at >= now - timedelta(days=max_window),
                )
            )
            .order_by(SentimentScore.created_at.desc())
        )
        scores = result.scalars().all()

        if not scores:
            # No sentiment data — return None features
            for window in window_days:
                features[f"avg_sentiment_{window}d"] = None
                features[f"sentiment_momentum_{window}d"] = None
                features[f"news_volume_{window}d"] = None
                features[f"max_sentiment_{window}d"] = None
                features[f"min_sentiment_{window}d"] = None
            features["news_volume_zscore"] = None
            return features

        # Convert to DataFrame for easy windowed computation
        df = pd.DataFrame([{
            "score": s.score,
            "magnitude": s.magnitude or 0,
            "created_at": s.created_at,
        } for s in scores])
        df = df.sort_values("created_at")

        for window in window_days:
            cutoff = now - timedelta(days=window)
            window_df = df[df["created_at"] >= cutoff]

            if len(window_df) > 0:
                features[f"avg_sentiment_{window}d"] = round(float(window_df["score"].mean()), 4)
                features[f"max_sentiment_{window}d"] = round(float(window_df["score"].max()), 4)
                features[f"min_sentiment_{window}d"] = round(float(window_df["score"].min()), 4)
                features[f"news_volume_{window}d"] = float(len(window_df))

                # Sentiment momentum: compare first half vs second half of window
                half = len(window_df) // 2
                if half > 0:
                    first_half = window_df.iloc[:half]["score"].mean()
                    second_half = window_df.iloc[half:]["score"].mean()
                    momentum = second_half - first_half
                    features[f"sentiment_momentum_{window}d"] = round(float(momentum), 4)
                else:
                    features[f"sentiment_momentum_{window}d"] = 0.0
            else:
                features[f"avg_sentiment_{window}d"] = None
                features[f"sentiment_momentum_{window}d"] = None
                features[f"news_volume_{window}d"] = 0.0
                features[f"max_sentiment_{window}d"] = None
                features[f"min_sentiment_{window}d"] = None

        # News volume z-score (recent 7d volume vs 30d avg)
        vol_7d = features.get("news_volume_7d", 0) or 0
        vol_30d = features.get("news_volume_30d", 0) or 0

        if vol_30d > 0:
            avg_daily_30d = vol_30d / 30
            avg_daily_7d = vol_7d / 7
            # Simple z-score approximation
            if avg_daily_30d > 0:
                std_approx = max(avg_daily_30d * 0.5, 1.0)
                features["news_volume_zscore"] = round(
                    (avg_daily_7d - avg_daily_30d) / std_approx, 4
                )
            else:
                features["news_volume_zscore"] = 0.0
        else:
            features["news_volume_zscore"] = None

    return features


async def analyze_and_store_article_sentiment(
    article_id: int, ticker: str, text: str
) -> Optional[Dict[str, float]]:
    """Analyze sentiment of an article and store the result.

    Args:
        article_id: ID of the news article.
        ticker: Associated ticker symbol.
        text: Article text to analyze.

    Returns:
        Sentiment scores dict or None on failure.
    """
    try:
        scores = compute_sentiment_score(text)

        async with get_standalone_session() as session:
            sentiment = SentimentScore(
                source_type="news_article",
                source_id=article_id,
                ticker=ticker,
                score=scores["score"],
                magnitude=scores["magnitude"],
                positive_score=scores["positive_score"],
                negative_score=scores["negative_score"],
                neutral_score=scores["neutral_score"],
                model_used="lexicon_v1",
                model_version="1.0.0",
                analyzed_at=datetime.now(timezone.utc),
            )
            session.add(sentiment)

        return scores

    except Exception as e:
        logger.error(f"Failed to analyze sentiment for article {article_id}: {e}")
        return None
