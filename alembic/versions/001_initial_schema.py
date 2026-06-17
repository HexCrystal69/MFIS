"""Initial schema - all 10 tables.

Revision ID: 001_initial
Revises: None
Create Date: 2026-06-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- companies ---
    op.create_table(
        "companies",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("ticker", sa.String(20), nullable=False),
        sa.Column("sector", sa.String(100), nullable=True),
        sa.Column("industry", sa.String(200), nullable=True),
        sa.Column("market_cap", sa.Float(), nullable=True),
        sa.Column("cik_number", sa.String(20), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("country", sa.String(100), nullable=True),
        sa.Column("website", sa.String(500), nullable=True),
        sa.Column("employees", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("ticker", name="uq_companies_ticker"),
    )
    op.create_index("ix_companies_ticker", "companies", ["ticker"])
    op.create_index("ix_companies_sector", "companies", ["sector"])
    op.create_index("ix_companies_industry", "companies", ["industry"])
    op.create_index("ix_companies_cik_number", "companies", ["cik_number"])

    # --- stocks ---
    op.create_table(
        "stocks",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("exchange", sa.String(50), nullable=False, server_default="NYSE"),
        sa.Column("currency", sa.String(10), nullable=False, server_default="USD"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_trade_price", sa.Float(), nullable=True),
        sa.Column("last_trade_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("company_id", "exchange", name="uq_stock_company_exchange"),
    )
    op.create_index("ix_stocks_company_id", "stocks", ["company_id"])

    # --- historical_prices ---
    op.create_table(
        "historical_prices",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("stock_id", sa.Integer(), sa.ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("open", sa.Float(), nullable=False),
        sa.Column("high", sa.Float(), nullable=False),
        sa.Column("low", sa.Float(), nullable=False),
        sa.Column("close", sa.Float(), nullable=False),
        sa.Column("adj_close", sa.Float(), nullable=True),
        sa.Column("volume", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("stock_id", "date", name="uq_historical_price_stock_date"),
    )
    op.create_index("ix_historical_prices_stock_date", "historical_prices", ["stock_id", "date"])
    op.create_index("ix_historical_prices_date", "historical_prices", ["date"])

    # --- news_articles ---
    op.create_table(
        "news_articles",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("title", sa.String(1000), nullable=False),
        sa.Column("source", sa.String(200), nullable=False),
        sa.Column("url", sa.String(2000), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("author", sa.String(300), nullable=True),
        sa.Column("tickers", ARRAY(sa.String(20)), nullable=True),
        sa.Column("metadata_extra", JSONB(), nullable=True),
        sa.Column("language", sa.String(10), nullable=False, server_default="en"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("url", name="uq_news_articles_url"),
    )
    op.create_index("ix_news_articles_published_at", "news_articles", ["published_at"])
    op.create_index("ix_news_articles_source", "news_articles", ["source"])
    op.create_index(
        "ix_news_articles_tickers", "news_articles", ["tickers"],
        postgresql_using="gin",
    )

    # --- earnings_reports ---
    op.create_table(
        "earnings_reports",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fiscal_year", sa.Integer(), nullable=False),
        sa.Column("fiscal_quarter", sa.Integer(), nullable=False),
        sa.Column("report_date", sa.Date(), nullable=True),
        sa.Column("revenue", sa.Float(), nullable=True),
        sa.Column("net_income", sa.Float(), nullable=True),
        sa.Column("eps", sa.Float(), nullable=True),
        sa.Column("eps_estimated", sa.Float(), nullable=True),
        sa.Column("revenue_estimated", sa.Float(), nullable=True),
        sa.Column("gross_profit", sa.Float(), nullable=True),
        sa.Column("operating_income", sa.Float(), nullable=True),
        sa.Column("ebitda", sa.Float(), nullable=True),
        sa.Column("total_assets", sa.Float(), nullable=True),
        sa.Column("total_liabilities", sa.Float(), nullable=True),
        sa.Column("total_equity", sa.Float(), nullable=True),
        sa.Column("cash_and_equivalents", sa.Float(), nullable=True),
        sa.Column("total_debt", sa.Float(), nullable=True),
        sa.Column("filing_type", sa.String(20), nullable=True),
        sa.Column("source", sa.String(100), nullable=True),
        sa.Column("raw_data", JSONB(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("company_id", "fiscal_year", "fiscal_quarter", name="uq_earnings_company_year_quarter"),
    )
    op.create_index("ix_earnings_reports_company_id", "earnings_reports", ["company_id"])
    op.create_index("ix_earnings_reports_report_date", "earnings_reports", ["report_date"])

    # --- financial_metrics ---
    op.create_table(
        "financial_metrics",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("metric_name", sa.String(100), nullable=False),
        sa.Column("metric_value", sa.Float(), nullable=False),
        sa.Column("period", sa.String(50), nullable=False),
        sa.Column("metric_category", sa.String(50), nullable=True),
        sa.Column("metadata_extra", JSONB(), nullable=True),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("company_id", "metric_name", "period", name="uq_financial_metric_company_name_period"),
    )
    op.create_index("ix_financial_metrics_company_id", "financial_metrics", ["company_id"])
    op.create_index("ix_financial_metrics_metric_name", "financial_metrics", ["metric_name"])
    op.create_index("ix_financial_metrics_category", "financial_metrics", ["metric_category"])
    op.create_index("ix_financial_metrics_calculated_at", "financial_metrics", ["calculated_at"])

    # --- sentiment_scores ---
    op.create_table(
        "sentiment_scores",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("source_type", sa.String(50), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(20), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("magnitude", sa.Float(), nullable=True),
        sa.Column("positive_score", sa.Float(), nullable=True),
        sa.Column("negative_score", sa.Float(), nullable=True),
        sa.Column("neutral_score", sa.Float(), nullable=True),
        sa.Column("model_used", sa.String(100), nullable=False, server_default="lexicon_v1"),
        sa.Column("model_version", sa.String(50), nullable=True),
        sa.Column("metadata_extra", JSONB(), nullable=True),
        sa.Column("analyzed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_sentiment_scores_ticker", "sentiment_scores", ["ticker"])
    op.create_index("ix_sentiment_scores_ticker_created", "sentiment_scores", ["ticker", "created_at"])
    op.create_index("ix_sentiment_scores_source", "sentiment_scores", ["source_type", "source_id"])
    op.create_index("ix_sentiment_scores_analyzed_at", "sentiment_scores", ["analyzed_at"])

    # --- risk_scores ---
    op.create_table(
        "risk_scores",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("risk_type", sa.String(50), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("risk_level", sa.String(20), nullable=True),
        sa.Column("factors", JSONB(), nullable=True),
        sa.Column("model_used", sa.String(100), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("previous_score", sa.Float(), nullable=True),
        sa.Column("score_change", sa.Float(), nullable=True),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_risk_scores_company_type", "risk_scores", ["company_id", "risk_type"])
    op.create_index("ix_risk_scores_calculated_at", "risk_scores", ["calculated_at"])
    op.create_index("ix_risk_scores_risk_level", "risk_scores", ["risk_level"])

    # --- predictions ---
    op.create_table(
        "predictions",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("stock_id", sa.Integer(), sa.ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("model_version", sa.String(50), nullable=True),
        sa.Column("prediction_type", sa.String(50), nullable=False, server_default="price"),
        sa.Column("predicted_value", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("upper_bound", sa.Float(), nullable=True),
        sa.Column("lower_bound", sa.Float(), nullable=True),
        sa.Column("horizon_days", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("target_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_value", sa.Float(), nullable=True),
        sa.Column("error", sa.Float(), nullable=True),
        sa.Column("features_used", JSONB(), nullable=True),
        sa.Column("predicted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_predictions_stock_created", "predictions", ["stock_id", "created_at"])
    op.create_index("ix_predictions_model", "predictions", ["model_name"])
    op.create_index("ix_predictions_target_date", "predictions", ["target_date"])

    # --- query_logs ---
    op.create_table(
        "query_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("user_id", sa.String(100), nullable=True),
        sa.Column("query_text", sa.Text(), nullable=True),
        sa.Column("query_type", sa.String(50), nullable=False),
        sa.Column("endpoint", sa.String(200), nullable=True),
        sa.Column("method", sa.String(10), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("response_time_ms", sa.Float(), nullable=True),
        sa.Column("cache_hit", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("result_count", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("request_metadata", JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_query_logs_created_at", "query_logs", ["created_at"])
    op.create_index("ix_query_logs_query_type", "query_logs", ["query_type"])
    op.create_index("ix_query_logs_user_id", "query_logs", ["user_id"])
    op.create_index("ix_query_logs_cache_hit", "query_logs", ["cache_hit"])


def downgrade() -> None:
    op.drop_table("query_logs")
    op.drop_table("predictions")
    op.drop_table("risk_scores")
    op.drop_table("sentiment_scores")
    op.drop_table("financial_metrics")
    op.drop_table("earnings_reports")
    op.drop_table("news_articles")
    op.drop_table("historical_prices")
    op.drop_table("stocks")
    op.drop_table("companies")
