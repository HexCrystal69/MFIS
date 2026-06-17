"""Tests for ETL pipelines and validators."""

import pytest
from datetime import date

from app.etl.validators import (
    PriceRecordValidator,
    CompanyRecordValidator,
    NewsRecordValidator,
    EarningsRecordValidator,
    SentimentRecordValidator,
    validate_price_records,
    validate_news_records,
    validate_earnings_records,
)
from app.etl.financial_news import extract_tickers_from_text, clean_html


class TestPriceRecordValidator:
    """Tests for OHLCV price record validation."""

    def test_valid_price_record(self):
        record = PriceRecordValidator(
            date=date(2024, 1, 15),
            open=150.0,
            high=155.0,
            low=148.0,
            close=153.0,
            volume=1000000,
        )
        assert record.close == 153.0
        assert record.volume == 1000000

    def test_invalid_negative_price(self):
        with pytest.raises(Exception):
            PriceRecordValidator(
                date=date(2024, 1, 15),
                open=-10.0,
                high=155.0,
                low=148.0,
                close=153.0,
                volume=1000000,
            )

    def test_invalid_high_less_than_low(self):
        with pytest.raises(Exception):
            PriceRecordValidator(
                date=date(2024, 1, 15),
                open=150.0,
                high=140.0,
                low=148.0,
                close=145.0,
                volume=1000000,
            )

    def test_negative_volume_rejected(self):
        with pytest.raises(Exception):
            PriceRecordValidator(
                date=date(2024, 1, 15),
                open=150.0,
                high=155.0,
                low=148.0,
                close=153.0,
                volume=-100,
            )


class TestCompanyRecordValidator:
    """Tests for company record validation."""

    def test_valid_company(self):
        record = CompanyRecordValidator(
            name="Apple Inc.",
            ticker="AAPL",
            sector="Technology",
        )
        assert record.ticker == "AAPL"

    def test_ticker_normalization(self):
        record = CompanyRecordValidator(
            name="Apple Inc.",
            ticker="aapl",
        )
        assert record.ticker == "AAPL"

    def test_invalid_ticker_characters(self):
        with pytest.raises(Exception):
            CompanyRecordValidator(
                name="Test",
                ticker="INVALID TICKER!",
            )

    def test_empty_name_rejected(self):
        with pytest.raises(Exception):
            CompanyRecordValidator(
                name="",
                ticker="TEST",
            )


class TestNewsRecordValidator:
    """Tests for news article validation."""

    def test_valid_news_article(self):
        record = NewsRecordValidator(
            title="Apple Reports Record Earnings",
            source="Financial Times",
            url="https://ft.com/article/123",
        )
        assert record.title == "Apple Reports Record Earnings"

    def test_invalid_url(self):
        with pytest.raises(Exception):
            NewsRecordValidator(
                title="Test",
                source="Test",
                url="not-a-valid-url",
            )

    def test_short_content_rejected(self):
        with pytest.raises(Exception):
            NewsRecordValidator(
                title="Test Article",
                source="Test Source",
                url="https://example.com/test",
                content="Too short",
            )


class TestEarningsRecordValidator:
    """Tests for earnings record validation."""

    def test_valid_earnings(self):
        record = EarningsRecordValidator(
            fiscal_year=2024,
            fiscal_quarter=3,
            revenue=100000000.0,
            eps=2.50,
        )
        assert record.fiscal_quarter == 3

    def test_invalid_quarter(self):
        with pytest.raises(Exception):
            EarningsRecordValidator(
                fiscal_year=2024,
                fiscal_quarter=5,
                revenue=100000000.0,
            )

    def test_no_financial_data_rejected(self):
        with pytest.raises(Exception):
            EarningsRecordValidator(
                fiscal_year=2024,
                fiscal_quarter=1,
            )


class TestSentimentRecordValidator:
    """Tests for sentiment score validation."""

    def test_valid_sentiment(self):
        record = SentimentRecordValidator(
            source_type="news_article",
            source_id=1,
            ticker="AAPL",
            score=0.75,
            magnitude=0.9,
        )
        assert record.score == 0.75

    def test_score_out_of_range(self):
        with pytest.raises(Exception):
            SentimentRecordValidator(
                source_type="news_article",
                source_id=1,
                ticker="AAPL",
                score=2.0,  # Must be -1 to 1
            )


class TestBatchValidation:
    """Tests for batch validation functions."""

    def test_validate_price_records_mixed(self):
        records = [
            {
                "date": date(2024, 1, 15),
                "open": 150.0,
                "high": 155.0,
                "low": 148.0,
                "close": 153.0,
                "volume": 1000000,
            },
            {
                "date": date(2024, 1, 16),
                "open": -1.0,  # Invalid
                "high": 155.0,
                "low": 148.0,
                "close": 153.0,
                "volume": 1000000,
            },
        ]
        valid, warnings = validate_price_records(records)
        assert len(valid) == 1
        assert len(warnings) > 0

    def test_validate_news_records(self):
        records = [
            {
                "title": "Test Article",
                "source": "Test Source",
                "url": "https://example.com/test",
            },
        ]
        valid, warnings = validate_news_records(records)
        assert len(valid) == 1


class TestTickerExtraction:
    """Tests for ticker mention extraction from text."""

    def test_extract_known_tickers(self):
        text = "Apple (AAPL) and Microsoft (MSFT) reported strong earnings"
        tickers = extract_tickers_from_text(text)
        assert "AAPL" in tickers
        assert "MSFT" in tickers

    def test_dollar_ticker_notation(self):
        text = "Buying $TSLA and $NVDA today"
        tickers = extract_tickers_from_text(text)
        assert "TSLA" in tickers
        assert "NVDA" in tickers

    def test_common_words_filtered(self):
        text = "THE CEO OF A NEW COMPANY IS HERE"
        tickers = extract_tickers_from_text(text)
        assert "THE" not in tickers
        assert "CEO" not in tickers
        assert "NEW" not in tickers

    def test_empty_text(self):
        assert extract_tickers_from_text("") == []
        assert extract_tickers_from_text(None) == []


class TestHTMLCleaning:
    """Tests for HTML content cleaning."""

    def test_clean_html_tags(self):
        html = "<p>Hello <b>world</b></p>"
        assert clean_html(html) == "Hello world"

    def test_clean_whitespace(self):
        html = "<p>Hello    \n\n   world</p>"
        result = clean_html(html)
        assert "  " not in result

    def test_empty_input(self):
        assert clean_html("") == ""
        assert clean_html(None) == ""
