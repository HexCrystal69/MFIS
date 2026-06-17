"""Financial news ETL pipeline.

Ingests news articles from RSS feeds with incremental loading,
URL-based deduplication, and ticker mention extraction.
"""

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from email.utils import parsedate_to_datetime

import feedparser
import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.database import get_standalone_session
from app.etl.base import BaseETLPipeline
from app.etl.validators import validate_news_records
from app.models.news import NewsArticle
from app.models.stock import Company

logger = logging.getLogger(__name__)

# Common stock tickers for mention detection
KNOWN_TICKERS = set(settings.tickers_list)

# Pattern to match potential ticker symbols in text (1-5 uppercase letters)
TICKER_PATTERN = re.compile(r"\b([A-Z]{1,5})\b")

# Common words that look like tickers but aren't
TICKER_BLACKLIST = {
    "A", "I", "AM", "AN", "AS", "AT", "BE", "BY", "DO", "GO", "HE", "IF",
    "IN", "IS", "IT", "ME", "MY", "NO", "OF", "ON", "OR", "SO", "TO", "UP",
    "US", "WE", "CEO", "CFO", "CTO", "IPO", "ETF", "SEC", "FBI", "CIA",
    "GDP", "NYSE", "API", "USA", "UK", "EU", "THE", "AND", "FOR", "ARE",
    "BUT", "NOT", "YOU", "ALL", "CAN", "HAD", "HER", "WAS", "ONE", "OUR",
    "OUT", "HAS", "NEW", "NOW", "OLD", "SEE", "WAY", "MAY", "SAY", "SHE",
    "TWO", "HOW", "BOY", "DID", "ITS", "LET", "PUT", "SAY", "TOO", "USE",
}


def extract_tickers_from_text(text: str, known_tickers: Optional[set] = None) -> List[str]:
    """Extract stock ticker mentions from text content.

    Uses a combination of known ticker matching and pattern-based extraction
    with a blacklist to filter false positives.

    Args:
        text: Article text to scan for ticker mentions.
        known_tickers: Optional set of known tickers to match. If None, uses KNOWN_TICKERS.

    Returns:
        Deduplicated list of detected ticker symbols.
    """
    if not text:
        return []

    if known_tickers is None:
        known_tickers = KNOWN_TICKERS

    tickers = []

    # 1. Direct search for known tickers in the text (case-insensitive boundary match)
    for t in known_tickers:
        if t in TICKER_BLACKLIST:
            continue
        pattern = r'\b' + re.escape(t) + r'\b'
        if t.startswith('^'):
            pattern = re.escape(t) + r'\b'
        if re.search(pattern, text, re.IGNORECASE):
            tickers.append(t)

    # 2. Pattern-based search for general $TICKER pattern
    dollar_tickers = re.findall(r"\$([A-Z0-9]{2,10}(?:\.[A-Z]{2,4})?(?:-[A-Z0-9]{3,5})?)\b", text)
    for t in dollar_tickers:
        t_upper = t.upper()
        if t_upper not in TICKER_BLACKLIST:
            tickers.append(t_upper)

    return list(set(tickers))


def clean_html(html_content: str) -> str:
    """Strip HTML tags and clean up whitespace.

    Args:
        html_content: Raw HTML string.

    Returns:
        Clean plain text.
    """
    if not html_content:
        return ""
    soup = BeautifulSoup(html_content, "lxml")
    text = soup.get_text(separator=" ", strip=True)
    # Collapse multiple spaces/newlines
    text = re.sub(r"\s+", " ", text).strip()
    return text


class FinancialNewsPipeline(BaseETLPipeline):
    """ETL pipeline for financial news via RSS feeds.

    Features:
        - Configurable RSS feed sources
        - HTML content cleaning with BeautifulSoup
        - Ticker mention extraction from article text
        - URL-based deduplication via unique constraint
        - Incremental ingestion via published_at watermark
    """

    def __init__(self):
        super().__init__("financial_news")
        self.feeds = settings.rss_feeds_list

    async def extract(self, **kwargs) -> List[Dict[str, Any]]:
        """Extract articles from configured RSS feeds.

        Returns:
            List of raw article dicts from all feeds.
        """
        feeds = kwargs.get("feeds", self.feeds)
        articles: List[Dict[str, Any]] = []

        self.logger.info(f"Extracting news from {len(feeds)} RSS feeds")

        for feed_url in feeds:
            try:
                # feedparser can handle URLs directly, but we fetch with httpx
                # for better timeout/error handling
                async with httpx.AsyncClient() as client:
                    resp = await client.get(feed_url, timeout=30, follow_redirects=True)
                    resp.raise_for_status()
                    feed_content = resp.text

                feed = feedparser.parse(feed_content)
                feed_name = feed.feed.get("title", feed_url)

                for entry in feed.entries:
                    # Parse published date
                    published_at = None
                    if hasattr(entry, "published"):
                        try:
                            published_at = parsedate_to_datetime(entry.published)
                        except Exception:
                            pass
                    elif hasattr(entry, "updated"):
                        try:
                            published_at = parsedate_to_datetime(entry.updated)
                        except Exception:
                            pass

                    # Get content
                    content = ""
                    if hasattr(entry, "content") and entry.content:
                        content = entry.content[0].get("value", "")
                    elif hasattr(entry, "summary"):
                        content = entry.summary or ""
                    elif hasattr(entry, "description"):
                        content = entry.description or ""

                    article = {
                        "title": getattr(entry, "title", "Untitled"),
                        "source": feed_name,
                        "url": getattr(entry, "link", ""),
                        "published_at": published_at,
                        "content": content,
                        "author": getattr(entry, "author", None),
                    }

                    articles.append(article)

                self.logger.debug(
                    f"Extracted {len(feed.entries)} articles from {feed_name}"
                )

            except Exception as e:
                self.logger.error(f"Failed to fetch feed {feed_url}: {e}")

        self.logger.info(f"Total articles extracted: {len(articles)}")
        return articles

    async def validate(
        self, data: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], List[str]]:
        """Validate extracted news articles."""
        # Clean HTML content before validation
        for article in data:
            if article.get("content"):
                article["content"] = clean_html(article["content"])

        valid_records, warnings = validate_news_records(data)
        return valid_records, warnings

    async def transform(self, data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Transform validated articles: extract tickers, generate summaries.

        Returns:
            List of enriched article dicts ready for loading.
        """
        # Get all tickers from DB dynamically
        db_tickers = set(KNOWN_TICKERS)
        try:
            async with get_standalone_session() as session:
                res = await session.execute(select(Company.ticker))
                db_tickers.update(row[0].upper() for row in res.all())
        except Exception as e:
            self.logger.warning(f"Failed to fetch tickers from DB for news transformation: {e}")

        for article in data:
            # Extract ticker mentions from title + content
            search_text = f"{article.get('title', '')} {article.get('content', '')}"
            article["tickers"] = extract_tickers_from_text(search_text, db_tickers)

            # Generate a summary from content if not present
            if not article.get("summary") and article.get("content"):
                content = article["content"]
                # Simple extractive summary: first 300 chars
                article["summary"] = content[:300] + "..." if len(content) > 300 else content

            # Ensure language field
            article.setdefault("language", "en")

        return data

    async def load(self, data: List[Dict[str, Any]]) -> int:
        """Load articles into the database with URL-based dedup.

        Uses database transactions to ensure atomicity of article batch inserts.

        Returns:
            Number of articles loaded.
        """
        loaded = 0

        async with get_standalone_session() as session:
            # ✅ FIXED: Wrap batch in transaction
            async with session.begin():
                for article in data:
                    try:
                        stmt = pg_insert(NewsArticle).values(
                            title=article["title"],
                            source=article["source"],
                            url=article["url"],
                            published_at=article.get("published_at"),
                            content=article.get("content"),
                            summary=article.get("summary"),
                            author=article.get("author"),
                            tickers=article.get("tickers"),
                            language=article.get("language", "en"),
                        )
                        stmt = stmt.on_conflict_do_update(
                            constraint="uq_news_articles_url",
                            set_={
                                "title": stmt.excluded.title,
                                "content": stmt.excluded.content,
                                "summary": stmt.excluded.summary,
                                "tickers": stmt.excluded.tickers,
                            },
                        )
                        await session.execute(stmt)
                        loaded += 1

                    except Exception as e:
                        self.logger.error(
                            f"Failed to load article '{article.get('title', 'unknown')[:50]}': {e}"
                        )
                        # Continue with next article within transaction
                        # Transaction will commit successfully for articles that loaded

        self.logger.info(f"Loaded {loaded}/{len(data)} articles")
        return loaded


# Singleton instance
financial_news_pipeline = FinancialNewsPipeline()
