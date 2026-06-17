"""Tests for feature computation modules."""

import pytest
import numpy as np
import pandas as pd
from datetime import date, timedelta

from app.features.technical import compute_technical_indicators, get_latest_technical_features
from app.features.volatility import compute_volatility_features
from app.features.sentiment import compute_sentiment_score


def _generate_price_data(days: int = 300) -> pd.DataFrame:
    """Generate synthetic price data for testing."""
    np.random.seed(42)
    dates = [date.today() - timedelta(days=days - i) for i in range(days)]

    # Random walk for close prices
    close = 100.0
    closes = []
    for _ in range(days):
        close *= 1 + np.random.normal(0, 0.02)
        closes.append(close)

    closes = np.array(closes)

    df = pd.DataFrame({
        "date": dates,
        "open": closes * (1 + np.random.uniform(-0.01, 0.01, days)),
        "high": closes * (1 + np.random.uniform(0, 0.03, days)),
        "low": closes * (1 - np.random.uniform(0, 0.03, days)),
        "close": closes,
        "volume": np.random.randint(100000, 10000000, days),
    })

    return df


class TestTechnicalIndicators:
    """Tests for technical indicator computation."""

    def test_compute_with_sufficient_data(self):
        df = _generate_price_data(300)
        result = compute_technical_indicators(df)

        # Should have added indicator columns
        assert "sma_20" in result.columns
        assert "sma_50" in result.columns
        assert "sma_200" in result.columns
        assert "ema_12" in result.columns
        assert "rsi_14" in result.columns
        assert "macd" in result.columns
        assert "bb_upper" in result.columns
        assert "vwap" in result.columns

    def test_sma_values_reasonable(self):
        df = _generate_price_data(100)
        result = compute_technical_indicators(df)

        # SMA should be in a reasonable range relative to close
        last_close = result.iloc[-1]["close"]
        sma_20 = result.iloc[-1]["sma_20"]
        if not np.isnan(sma_20):
            assert 0.5 * last_close < sma_20 < 2.0 * last_close

    def test_rsi_in_valid_range(self):
        df = _generate_price_data(100)
        result = compute_technical_indicators(df)

        rsi_values = result["rsi_14"].dropna()
        assert (rsi_values >= 0).all()
        assert (rsi_values <= 100).all()

    def test_empty_dataframe(self):
        df = pd.DataFrame()
        result = compute_technical_indicators(df)
        assert result.empty

    def test_insufficient_data(self):
        df = _generate_price_data(5)
        result = compute_technical_indicators(df)
        # Should not crash, but many indicators will be NaN
        assert len(result) == 5

    def test_get_latest_features(self):
        df = _generate_price_data(100)
        features = get_latest_technical_features(df)

        assert isinstance(features, dict)
        assert len(features) > 0
        assert "sma_20" in features


class TestVolatilityFeatures:
    """Tests for volatility feature computation."""

    def test_compute_volatility(self):
        df = _generate_price_data(300)
        features = compute_volatility_features(df)

        assert isinstance(features, dict)
        assert "realized_vol_20d" in features
        assert "parkinson_vol_20d" in features
        assert "garman_klass_vol_20d" in features
        assert "atr_14" in features
        assert "relative_volume_20d" in features

    def test_volatility_positive(self):
        df = _generate_price_data(300)
        features = compute_volatility_features(df)

        for key in ["realized_vol_20d", "realized_vol_60d", "atr_14"]:
            if features.get(key) is not None:
                assert features[key] >= 0, f"{key} should be non-negative"

    def test_drawdown_negative(self):
        df = _generate_price_data(100)
        features = compute_volatility_features(df)

        for key in ["max_drawdown_20d", "max_drawdown_60d"]:
            if features.get(key) is not None:
                assert features[key] <= 0, f"{key} should be <= 0"

    def test_empty_dataframe(self):
        df = pd.DataFrame()
        features = compute_volatility_features(df)
        assert features == {}


class TestSentimentScoring:
    """Tests for lexicon-based sentiment scoring."""

    def test_positive_text(self):
        text = "The company reported excellent growth with record profits and strong revenue."
        result = compute_sentiment_score(text)

        assert result["score"] > 0
        assert result["positive_score"] > result["negative_score"]

    def test_negative_text(self):
        text = "The stock declined sharply amid concerns about bankruptcy and mounting debt."
        result = compute_sentiment_score(text)

        assert result["score"] < 0
        assert result["negative_score"] > result["positive_score"]

    def test_neutral_text(self):
        text = "The meeting was held on Tuesday at the main office building."
        result = compute_sentiment_score(text)

        assert result["score"] == 0
        assert result["neutral_score"] == 1.0

    def test_negation_handling(self):
        text = "The company did not fail and was not in decline."
        result = compute_sentiment_score(text)

        # Negation should flip sentiment
        assert result["score"] >= 0  # "not fail" and "not decline" → positive

    def test_empty_text(self):
        result = compute_sentiment_score("")
        assert result["score"] == 0.0
        assert result["magnitude"] == 0.0

    def test_score_bounds(self):
        # Very positive text
        text = " ".join(["growth profit gain success"] * 100)
        result = compute_sentiment_score(text)
        assert -1.0 <= result["score"] <= 1.0
        assert 0.0 <= result["magnitude"] <= 1.0

    def test_intensifier_handling(self):
        text_normal = "The results were good."
        text_intensified = "The results were extremely good."

        score_normal = compute_sentiment_score(text_normal)
        score_intensified = compute_sentiment_score(text_intensified)

        # Intensified version should have higher positive component
        assert score_intensified["positive_score"] >= score_normal["positive_score"]
