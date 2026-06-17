"""ETL pipeline management API routes."""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter

from app.etl.scheduler import trigger_pipeline, get_all_pipeline_status

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/etl", tags=["etl"])


@router.post("/trigger/{pipeline_name}")
async def trigger_etl_pipeline(pipeline_name: str):
    """Manually trigger an ETL pipeline.

    Valid pipeline names:
        - yahoo_finance
        - sec_filings
        - financial_news
        - feature_computation
    """
    result = await trigger_pipeline(pipeline_name)
    return result


@router.get("/status")
async def get_etl_status():
    """Get status of all ETL pipelines.

    Returns current status, last run time, and next scheduled run for each pipeline.
    """
    status = get_all_pipeline_status()
    return {
        "pipelines": status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/status/{pipeline_name}")
async def get_pipeline_status(pipeline_name: str):
    """Get status of a specific ETL pipeline."""
    all_status = get_all_pipeline_status()
    pipeline = all_status.get(pipeline_name)

    if not pipeline:
        return {
            "pipeline": pipeline_name,
            "status": "unknown",
            "message": "Pipeline not found",
        }

    return {
        "pipeline": pipeline_name,
        **pipeline,
    }
