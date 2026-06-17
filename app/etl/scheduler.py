"""ETL pipeline scheduler.

Uses APScheduler to orchestrate periodic execution of all ETL pipelines
and feature computation jobs. Provides manual trigger and status endpoints.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import settings

logger = logging.getLogger(__name__)

# Global scheduler instance
_scheduler: Optional[AsyncIOScheduler] = None

# Pipeline run status tracking
_pipeline_status: Dict[str, Dict[str, Any]] = {}


def _parse_cron(cron_expr: str) -> Dict[str, str]:
    """Parse a 5-field cron expression into APScheduler kwargs.

    Args:
        cron_expr: Standard cron string (minute hour day month day_of_week)

    Returns:
        Dict with APScheduler CronTrigger fields
    """
    parts = cron_expr.strip().split()
    if len(parts) != 5:
        raise ValueError(f"Invalid cron expression: {cron_expr}")

    return {
        "minute": parts[0],
        "hour": parts[1],
        "day": parts[2],
        "month": parts[3],
        "day_of_week": parts[4],
    }


async def _run_pipeline(pipeline_name: str) -> None:
    """Execute a pipeline by name and track its status.

    This is the wrapper function called by APScheduler jobs.
    """
    _pipeline_status[pipeline_name] = {
        "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "finished_at": None,
        "result": None,
    }

    try:
        if pipeline_name == "yahoo_finance":
            from app.etl.yahoo_finance import yahoo_finance_pipeline
            result = await yahoo_finance_pipeline.run()
        elif pipeline_name == "sec_filings":
            from app.etl.sec_filings import sec_filings_pipeline
            result = await sec_filings_pipeline.run()
        elif pipeline_name == "financial_news":
            from app.etl.financial_news import financial_news_pipeline
            result = await financial_news_pipeline.run()
        elif pipeline_name == "feature_computation":
            from app.features.store import feature_store
            result = await feature_store.compute_all_features()
        else:
            logger.error(f"Unknown pipeline: {pipeline_name}")
            _pipeline_status[pipeline_name]["status"] = "error"
            _pipeline_status[pipeline_name]["result"] = "Unknown pipeline"
            return

        _pipeline_status[pipeline_name].update({
            "status": "completed",
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "result": result.to_dict() if hasattr(result, "to_dict") else str(result),
        })

    except Exception as e:
        logger.error(f"Pipeline {pipeline_name} failed: {e}")
        _pipeline_status[pipeline_name].update({
            "status": "failed",
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "result": str(e),
        })


async def init_scheduler() -> AsyncIOScheduler:
    """Initialize and start the APScheduler with configured jobs.

    Returns:
        The running scheduler instance.
    """
    global _scheduler

    if _scheduler is not None:
        return _scheduler

    _scheduler = AsyncIOScheduler(
        timezone="UTC",
        job_defaults={
            "coalesce": True,       # Collapse missed runs into one
            "max_instances": 1,     # No parallel runs of same job
            "misfire_grace_time": 300,  # 5 min grace for misfires
        },
    )

    # --- Register scheduled jobs ---

    if settings.yahoo_finance_enabled:
        cron_args = _parse_cron(settings.yahoo_finance_schedule_cron)
        _scheduler.add_job(
            _run_pipeline,
            trigger=CronTrigger(**cron_args),
            args=["yahoo_finance"],
            id="etl_yahoo_finance",
            name="Yahoo Finance ETL",
            replace_existing=True,
        )
        logger.info(f"Scheduled Yahoo Finance ETL: {settings.yahoo_finance_schedule_cron}")

    if settings.sec_filings_enabled:
        cron_args = _parse_cron(settings.sec_filings_schedule_cron)
        _scheduler.add_job(
            _run_pipeline,
            trigger=CronTrigger(**cron_args),
            args=["sec_filings"],
            id="etl_sec_filings",
            name="SEC Filings ETL",
            replace_existing=True,
        )
        logger.info(f"Scheduled SEC Filings ETL: {settings.sec_filings_schedule_cron}")

    if settings.news_ingestion_enabled:
        cron_args = _parse_cron(settings.news_ingestion_schedule_cron)
        _scheduler.add_job(
            _run_pipeline,
            trigger=CronTrigger(**cron_args),
            args=["financial_news"],
            id="etl_financial_news",
            name="Financial News ETL",
            replace_existing=True,
        )
        logger.info(f"Scheduled Financial News ETL: {settings.news_ingestion_schedule_cron}")

    # Feature computation
    cron_args = _parse_cron(settings.feature_computation_schedule_cron)
    _scheduler.add_job(
        _run_pipeline,
        trigger=CronTrigger(**cron_args),
        args=["feature_computation"],
        id="feature_computation",
        name="Feature Computation",
        replace_existing=True,
    )
    logger.info(f"Scheduled Feature Computation: {settings.feature_computation_schedule_cron}")

    _scheduler.start()
    logger.info("ETL scheduler started")

    return _scheduler


async def shutdown_scheduler() -> None:
    """Gracefully shut down the scheduler."""
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("ETL scheduler shut down")


async def trigger_pipeline(pipeline_name: str) -> Dict[str, Any]:
    """Manually trigger a pipeline run.

    Args:
        pipeline_name: Name of the pipeline to run.

    Returns:
        Dict with trigger status.
    """
    valid_pipelines = ["yahoo_finance", "sec_filings", "financial_news", "feature_computation"]

    if pipeline_name not in valid_pipelines:
        return {
            "pipeline": pipeline_name,
            "status": "error",
            "message": f"Unknown pipeline. Valid: {valid_pipelines}",
        }

    # Check if already running
    current = _pipeline_status.get(pipeline_name, {})
    if current.get("status") == "running":
        return {
            "pipeline": pipeline_name,
            "status": "already_running",
            "message": "Pipeline is already running",
            "started_at": current.get("started_at"),
        }

    # Run in background via scheduler
    if _scheduler:
        _scheduler.add_job(
            _run_pipeline,
            args=[pipeline_name],
            id=f"manual_{pipeline_name}_{datetime.now().timestamp()}",
            name=f"Manual {pipeline_name}",
            replace_existing=False,
        )
    else:
        # Direct run if scheduler not initialized
        await _run_pipeline(pipeline_name)

    return {
        "pipeline": pipeline_name,
        "status": "triggered",
        "message": f"Pipeline {pipeline_name} triggered",
        "triggered_at": datetime.now(timezone.utc).isoformat(),
    }


def get_all_pipeline_status() -> Dict[str, Any]:
    """Get status of all registered pipelines.

    Returns:
        Dict mapping pipeline names to their current status.
    """
    all_pipelines = ["yahoo_finance", "sec_filings", "financial_news", "feature_computation"]
    status = {}

    for name in all_pipelines:
        if name in _pipeline_status:
            status[name] = _pipeline_status[name]
        else:
            status[name] = {"status": "never_run", "last_run": None}

    # Add scheduled job info
    if _scheduler:
        for job in _scheduler.get_jobs():
            job_pipeline = None
            if job.args:
                job_pipeline = job.args[0]
            if job_pipeline and job_pipeline in status:
                status[job_pipeline]["next_run"] = (
                    job.next_run_time.isoformat() if job.next_run_time else None
                )

    return status
