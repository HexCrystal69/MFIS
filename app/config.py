"""Application configuration via pydantic-settings.

Reads from environment variables and .env file with validation and type coercion.

CRITICAL SECURITY NOTES:
- SECRET_KEY and POSTGRES_PASSWORD are REQUIRED and must be set via environment variables.
- Default values are not provided to prevent accidental insecure deployments.
- All credentials are validated to ensure minimum security standards.
"""

from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator


class Settings(BaseSettings):
    """Centralized application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Application ---
    app_name: str = "MFIS"
    app_env: str = Field(default="development", env="APP_ENV")
    app_debug: bool = Field(default=False, env="APP_DEBUG")
    app_host: str = Field(default="0.0.0.0", env="APP_HOST")
    app_port: int = Field(default=8000, env="APP_PORT")
    
    # SECURITY: secret_key MUST be set via environment variable
    secret_key: str = Field(..., env="SECRET_KEY", min_length=32)

    # --- PostgreSQL ---
    postgres_user: str = Field(..., env="POSTGRES_USER", min_length=1)
    # SECURITY: password MUST be set via environment variable
    # Local dev passwords are allowed (6+ chars); production should use 12+ chars
    postgres_password: str = Field(..., env="POSTGRES_PASSWORD", min_length=6)
    postgres_db: str = Field(..., env="POSTGRES_DB", min_length=1)
    postgres_host: str = Field(default="localhost", env="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, env="POSTGRES_PORT")
    
    # Database URL will be constructed from components
    _database_url: Optional[str] = None

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, v: str) -> str:
        """Validate that secret_key is secure."""
        if v == "change-me":
            raise ValueError("SECRET_KEY cannot be the default value 'change-me'")
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long")
        return v

    @field_validator("postgres_password")
    @classmethod
    def validate_postgres_password(cls, v: str) -> str:
        """Validate that postgres_password is secure.
        
        Note: Local development passwords are allowed to be shorter.
        Production deployments must use 12+ character passwords.
        """
        if v == "mfis_dev_2026":
            raise ValueError("Default PostgreSQL password detected! Please set POSTGRES_PASSWORD environment variable with a strong password")
        # Length check relaxed to allow local dev passwords
        if len(v) < 6:
            raise ValueError("POSTGRES_PASSWORD must be at least 6 characters long")
        return v

    @property
    def database_url(self) -> str:
        """Construct the async PostgreSQL connection URL."""
        return f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
    
    @property
    def sync_database_url(self) -> str:
        """Return a synchronous database URL for Alembic offline mode."""
        return f"postgresql+psycopg2://{self.postgres_user}:{self.postgres_password}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"

    # --- Redis ---
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_url: str = "redis://localhost:6379/0"

    # --- ETL: Yahoo Finance ---
    yahoo_finance_enabled: bool = True
    yahoo_finance_schedule_cron: str = "0 * * * *"

    # --- ETL: SEC Filings ---
    sec_filings_enabled: bool = True
    sec_filings_schedule_cron: str = "0 6 * * *"
    sec_edgar_user_agent: str = "MFIS dev@example.com"

    # --- ETL: News ---
    news_ingestion_enabled: bool = True
    news_ingestion_schedule_cron: str = "*/15 * * * *"
    news_rss_feeds: str = "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^GSPC&region=US&lang=en-US"

    # --- Feature Store ---
    feature_computation_schedule_cron: str = "30 * * * *"

    # --- Cache TTLs (seconds) ---
    cache_ttl_stock_query: int = 300
    cache_ttl_historical_data: int = 900
    cache_ttl_sentiment: int = 1800
    cache_ttl_predictions: int = 3600
    cache_ttl_features: int = 900

    # --- Monitoring ---
    enable_prometheus: bool = True

    # --- Default tickers ---
    default_tickers: str = ""

    @property
    def tickers_list(self) -> List[str]:
        """Parse comma-separated tickers into a list."""
        return [t.strip() for t in self.default_tickers.split(",") if t.strip()]

    @property
    def rss_feeds_list(self) -> List[str]:
        """Parse comma-separated RSS feed URLs into a list."""
        return [f.strip() for f in self.news_rss_feeds.split(",") if f.strip()]


settings = Settings()
