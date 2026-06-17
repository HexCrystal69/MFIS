"""Abstract base class for all ETL pipelines.

Provides a standardized extract → validate → transform → load workflow with:
- Retry logic via tenacity
- Structured logging
- Prometheus metrics emission
- Incremental watermark tracking
- Error recovery with dead-letter logging
"""

import logging
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)

from app.monitoring.metrics import (
    etl_pipeline_duration,
    etl_pipeline_records_processed,
    etl_pipeline_errors,
    etl_pipeline_last_success,
)

logger = logging.getLogger(__name__)


class ETLResult:
    """Result of an ETL pipeline run."""

    def __init__(self, pipeline_name: str):
        self.pipeline_name = pipeline_name
        self.start_time: datetime = datetime.now(timezone.utc)
        self.end_time: Optional[datetime] = None
        self.records_extracted: int = 0
        self.records_validated: int = 0
        self.records_loaded: int = 0
        self.records_skipped: int = 0
        self.records_failed: int = 0
        self.errors: List[Dict[str, Any]] = []
        self.warnings: List[str] = []
        self.status: str = "pending"

    def mark_complete(self) -> None:
        self.end_time = datetime.now(timezone.utc)
        self.status = "completed" if not self.errors else "completed_with_errors"

    def mark_failed(self, error: str) -> None:
        self.end_time = datetime.now(timezone.utc)
        self.status = "failed"
        self.errors.append({"error": error, "time": datetime.now(timezone.utc).isoformat()})

    @property
    def duration_seconds(self) -> float:
        if self.end_time and self.start_time:
            return (self.end_time - self.start_time).total_seconds()
        return 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pipeline": self.pipeline_name,
            "status": self.status,
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_seconds": self.duration_seconds,
            "records_extracted": self.records_extracted,
            "records_validated": self.records_validated,
            "records_loaded": self.records_loaded,
            "records_skipped": self.records_skipped,
            "records_failed": self.records_failed,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
        }


class BaseETLPipeline(ABC):
    """Abstract base class for all ETL pipelines.

    Subclasses must implement:
        - extract() → raw data
        - validate(data) → validated data
        - transform(data) → transformed data
        - load(data) → number of records loaded

    The run() method orchestrates the full pipeline with retries,
    metrics, and error handling.
    """

    def __init__(self, name: str):
        self.name = name
        self.logger = logging.getLogger(f"etl.{name}")
        self._last_result: Optional[ETLResult] = None

    @abstractmethod
    async def extract(self, **kwargs) -> Any:
        """Extract raw data from the source.

        Returns:
            Raw extracted data (DataFrames, dicts, lists, etc.)
        """
        ...

    @abstractmethod
    async def validate(self, data: Any) -> Tuple[Any, List[str]]:
        """Validate extracted data.

        Returns:
            Tuple of (validated_data, list_of_warning_messages)
        """
        ...

    @abstractmethod
    async def transform(self, data: Any) -> Any:
        """Transform validated data into the target schema.

        Returns:
            Transformed data ready for loading.
        """
        ...

    @abstractmethod
    async def load(self, data: Any) -> int:
        """Load transformed data into the database.

        Uses upsert (ON CONFLICT DO UPDATE) for idempotent loads.

        Returns:
            Number of records loaded.
        """
        ...

    async def get_watermark(self) -> Optional[str]:
        """Get the last ingestion watermark for incremental loads.

        Override in subclasses to implement watermark tracking.

        Returns:
            Watermark string (e.g., last date, last ID) or None for full load.
        """
        return None

    async def set_watermark(self, watermark: str) -> None:
        """Persist the watermark after a successful load.

        Override in subclasses to implement watermark tracking.
        """
        pass

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type((ConnectionError, TimeoutError, OSError)),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def _extract_with_retry(self, **kwargs) -> Any:
        """Extraction with automatic retry on transient failures."""
        return await self.extract(**kwargs)

    async def run(self, **kwargs) -> ETLResult:
        """Execute the full ETL pipeline.

        Orchestrates extract → validate → transform → load with metrics and error handling.

        Returns:
            ETLResult with run statistics.
        """
        result = ETLResult(self.name)
        start = time.monotonic()

        self.logger.info(f"Starting ETL pipeline: {self.name}")

        try:
            # --- Extract ---
            self.logger.info(f"[{self.name}] Extracting data...")
            raw_data = await self._extract_with_retry(**kwargs)
            if raw_data is None or (hasattr(raw_data, "__len__") and len(raw_data) == 0):
                self.logger.info(f"[{self.name}] No new data to process")
                result.status = "no_data"
                result.mark_complete()
                return result

            result.records_extracted = len(raw_data) if hasattr(raw_data, "__len__") else 1
            self.logger.info(f"[{self.name}] Extracted {result.records_extracted} records")

            # --- Validate ---
            self.logger.info(f"[{self.name}] Validating data...")
            validated_data, warnings = await self.validate(raw_data)
            result.warnings.extend(warnings)
            result.records_validated = len(validated_data) if hasattr(validated_data, "__len__") else 1
            result.records_skipped = result.records_extracted - result.records_validated

            if warnings:
                self.logger.warning(f"[{self.name}] Validation warnings: {len(warnings)}")

            # --- Transform ---
            self.logger.info(f"[{self.name}] Transforming data...")
            transformed_data = await self.transform(validated_data)

            # --- Load ---
            self.logger.info(f"[{self.name}] Loading data...")
            records_loaded = await self.load(transformed_data)
            result.records_loaded = records_loaded

            result.mark_complete()
            self.logger.info(
                f"[{self.name}] Pipeline completed successfully. "
                f"Loaded {records_loaded}/{result.records_extracted} records "
                f"in {result.duration_seconds:.2f}s"
            )

            # --- Metrics ---
            elapsed = time.monotonic() - start
            etl_pipeline_duration.labels(pipeline_name=self.name).observe(elapsed)
            etl_pipeline_records_processed.labels(pipeline_name=self.name).inc(records_loaded)
            etl_pipeline_last_success.labels(pipeline_name=self.name).set(time.time())

        except Exception as e:
            elapsed = time.monotonic() - start
            error_msg = f"{type(e).__name__}: {str(e)}"
            result.mark_failed(error_msg)

            self.logger.error(f"[{self.name}] Pipeline failed after {elapsed:.2f}s: {error_msg}")
            etl_pipeline_errors.labels(
                pipeline_name=self.name, error_type=type(e).__name__
            ).inc()
            etl_pipeline_duration.labels(pipeline_name=self.name).observe(elapsed)

        self._last_result = result
        return result

    @property
    def last_result(self) -> Optional[ETLResult]:
        """Get the result of the last pipeline run."""
        return self._last_result

    def get_status(self) -> Dict[str, Any]:
        """Get current pipeline status."""
        if self._last_result:
            return self._last_result.to_dict()
        return {
            "pipeline": self.name,
            "status": "never_run",
            "last_run": None,
        }
