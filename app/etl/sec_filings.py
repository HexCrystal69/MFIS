"""SEC EDGAR filings ETL pipeline.

Ingests earnings data from SEC EDGAR XBRL API for company financial reports
(10-K, 10-Q filings) with incremental loading and upsert-based deduplication.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.database import get_standalone_session
from app.etl.base import BaseETLPipeline
from app.etl.validators import validate_earnings_records
from app.models.earnings import EarningsReport
from app.models.stock import Company

logger = logging.getLogger(__name__)

# SEC EDGAR API base URL
SEC_EDGAR_BASE = "https://data.sec.gov"
SEC_COMPANY_TICKERS_URL = f"{SEC_EDGAR_BASE}/files/company_tickers.json"


class SECFilingsPipeline(BaseETLPipeline):
    """ETL pipeline for SEC EDGAR filings.

    Features:
        - Fetches from SEC EDGAR XBRL companion API
        - Maps CIK numbers to company tickers
        - Extracts revenue, net income, EPS from financial statements
        - Incremental ingestion via watermark on accession numbers
        - Upsert on (company_id, fiscal_year, fiscal_quarter)
    """

    def __init__(self):
        super().__init__("sec_filings")
        self.user_agent = settings.sec_edgar_user_agent
        self.tickers = settings.tickers_list

    async def _get_cik_mapping(self) -> Dict[str, str]:
        """Fetch CIK-to-ticker mapping from SEC EDGAR.

        Returns:
            Dict mapping ticker -> CIK number
        """
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                SEC_COMPANY_TICKERS_URL,
                headers={"User-Agent": self.user_agent},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()

            mapping = {}
            for entry in data.values():
                ticker = entry.get("ticker", "").upper()
                cik = str(entry.get("cik_str", "")).zfill(10)
                if ticker:
                    mapping[ticker] = cik

            return mapping

    async def _fetch_company_facts(self, cik: str) -> Dict[str, Any]:
        """Fetch company financial facts from SEC EDGAR XBRL API.

        Args:
            cik: 10-digit CIK number

        Returns:
            Parsed JSON response with financial facts
        """
        url = f"{SEC_EDGAR_BASE}/api/xbrl/companyfacts/CIK{cik}.json"
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                url,
                headers={"User-Agent": self.user_agent},
                timeout=30,
            )
            resp.raise_for_status()
            return resp.json()

    def _extract_financial_data(
        self, facts: Dict[str, Any], ticker: str
    ) -> List[Dict[str, Any]]:
        """Extract earnings data from SEC XBRL facts.

        Parses us-gaap financial statement items to build earnings records.
        """
        records: List[Dict[str, Any]] = []
        us_gaap = facts.get("facts", {}).get("us-gaap", {})

        # Key financial metrics to extract
        metrics_map = {
            "Revenues": "revenue",
            "RevenueFromContractWithCustomerExcludingAssessedTax": "revenue",
            "NetIncomeLoss": "net_income",
            "EarningsPerShareBasic": "eps",
            "EarningsPerShareDiluted": "eps",
            "GrossProfit": "gross_profit",
            "OperatingIncomeLoss": "operating_income",
            "Assets": "total_assets",
            "Liabilities": "total_liabilities",
            "StockholdersEquity": "total_equity",
            "CashAndCashEquivalentsAtCarryingValue": "cash_and_equivalents",
            "LongTermDebt": "total_debt",
        }

        # Collect all quarterly data points
        quarterly_data: Dict[str, Dict[str, Any]] = {}

        for sec_concept, field_name in metrics_map.items():
            concept_data = us_gaap.get(sec_concept, {})
            units = concept_data.get("units", {})

            # Try USD first, then USD/shares for EPS
            unit_data = units.get("USD", units.get("USD/shares", []))

            for item in unit_data:
                form = item.get("form", "")
                if form not in ("10-K", "10-Q"):
                    continue

                fiscal_year = item.get("fy")
                fiscal_quarter = item.get("fp", "")

                # Parse fiscal quarter
                if fiscal_quarter == "FY":
                    quarter = 4
                elif fiscal_quarter.startswith("Q"):
                    try:
                        quarter = int(fiscal_quarter[1])
                    except (ValueError, IndexError):
                        continue
                else:
                    continue

                if not fiscal_year:
                    continue

                key = f"{fiscal_year}-Q{quarter}"
                if key not in quarterly_data:
                    quarterly_data[key] = {
                        "fiscal_year": int(fiscal_year),
                        "fiscal_quarter": quarter,
                        "filing_type": form,
                        "source": "sec_edgar",
                    }

                # Only set if not already set (first occurrence wins)
                if field_name not in quarterly_data[key]:
                    quarterly_data[key][field_name] = item.get("val")

                # Capture report date
                if "report_date" not in quarterly_data[key] and item.get("end"):
                    quarterly_data[key]["report_date"] = item["end"]

        # Convert to list
        for key, data in quarterly_data.items():
            # Only include if has at least revenue, net_income, or eps
            if any(data.get(f) is not None for f in ["revenue", "net_income", "eps"]):
                records.append(data)

        return records

    async def extract(self, **kwargs) -> Dict[str, Any]:
        """Extract financial data from SEC EDGAR for tracked tickers.

        Returns:
            Dict mapping ticker -> list of earnings records
        """
        tickers = kwargs.get("tickers", self.tickers)
        self.logger.info(f"Extracting SEC filings for {len(tickers)} tickers")

        # Get CIK mapping
        try:
            cik_mapping = await self._get_cik_mapping()
        except Exception as e:
            self.logger.error(f"Failed to fetch CIK mapping: {e}")
            return {}

        extracted: Dict[str, Any] = {}

        for ticker in tickers:
            cik = cik_mapping.get(ticker)
            if not cik:
                self.logger.warning(f"[{ticker}] No CIK mapping found")
                continue

            try:
                facts = await self._fetch_company_facts(cik)
                records = self._extract_financial_data(facts, ticker)
                extracted[ticker] = {
                    "cik": cik,
                    "records": records,
                }
                self.logger.debug(f"[{ticker}] Extracted {len(records)} earnings records")
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404:
                    self.logger.warning(f"[{ticker}] No SEC data found (CIK: {cik})")
                else:
                    self.logger.error(f"[{ticker}] SEC API error: {e}")
            except Exception as e:
                self.logger.error(f"[{ticker}] Extraction failed: {e}")

        return extracted

    async def validate(self, data: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
        """Validate extracted earnings records."""
        warnings: List[str] = []
        validated: Dict[str, Any] = {}

        for ticker, ticker_data in data.items():
            records = ticker_data.get("records", [])
            if not records:
                warnings.append(f"[{ticker}] No earnings records")
                continue

            valid_records, record_warnings = validate_earnings_records(records)
            warnings.extend([f"[{ticker}] {w}" for w in record_warnings])

            validated[ticker] = {
                "cik": ticker_data["cik"],
                "records": valid_records,
            }

        return validated, warnings

    async def transform(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Transform validated data — minimal transformation needed as
        the extract phase already structures data appropriately."""
        return data

    async def load(self, data: Dict[str, Any]) -> int:
        """Load earnings records into the database with upsert semantics.

        Uses database transactions to ensure atomicity: either all records for a ticker
        are loaded, or the entire ticker batch is rolled back on error.

        Returns:
            Total number of earnings records loaded.
        """
        total_loaded = 0

        async with get_standalone_session() as session:
            for ticker, ticker_data in data.items():
                try:
                    # ✅ FIXED: Wrap entire ticker load in a transaction
                    async with session.begin_nested():  # Savepoint for per-ticker rollback
                        # Get or verify company exists
                        result = await session.execute(
                            select(Company.id).where(Company.ticker == ticker)
                        )
                        company_id = result.scalar_one_or_none()

                        if company_id is None:
                            self.logger.warning(
                                f"[{ticker}] Company not found in DB, skipping. "
                                f"Run yahoo_finance pipeline first."
                            )
                            continue

                        # Update CIK if we have it
                        cik = ticker_data.get("cik")
                        if cik:
                            await session.execute(
                                Company.__table__.update()
                                .where(Company.id == company_id)
                                .values(cik_number=cik)
                            )

                        # Upsert earnings records
                        for record in ticker_data.get("records", []):
                            record["company_id"] = company_id

                            # Handle report_date string -> date
                            if isinstance(record.get("report_date"), str):
                                try:
                                    record["report_date"] = datetime.strptime(
                                        record["report_date"], "%Y-%m-%d"
                                    ).date()
                                except ValueError:
                                    record["report_date"] = None

                            stmt = pg_insert(EarningsReport).values(**record)
                            stmt = stmt.on_conflict_do_update(
                                constraint="uq_earnings_company_year_quarter",
                                set_={
                                    "revenue": stmt.excluded.revenue,
                                    "net_income": stmt.excluded.net_income,
                                    "eps": stmt.excluded.eps,
                                    "eps_estimated": stmt.excluded.eps_estimated,
                                    "gross_profit": stmt.excluded.gross_profit,
                                    "operating_income": stmt.excluded.operating_income,
                                    "total_assets": stmt.excluded.total_assets,
                                    "total_liabilities": stmt.excluded.total_liabilities,
                                    "total_equity": stmt.excluded.total_equity,
                                    "cash_and_equivalents": stmt.excluded.cash_and_equivalents,
                                    "total_debt": stmt.excluded.total_debt,
                                    "report_date": stmt.excluded.report_date,
                                    "filing_type": stmt.excluded.filing_type,
                                    "source": stmt.excluded.source,
                                },
                            )
                            await session.execute(stmt)

                        total_loaded += len(ticker_data.get("records", []))
                        self.logger.info(
                            f"[{ticker}] Loaded {len(ticker_data.get('records', []))} earnings records"
                        )

                except Exception as e:
                    self.logger.error(f"[{ticker}] Load failed: {e}")
                    # Savepoint rolled back automatically on exception

        return total_loaded


# Singleton instance
sec_filings_pipeline = SECFilingsPipeline()
