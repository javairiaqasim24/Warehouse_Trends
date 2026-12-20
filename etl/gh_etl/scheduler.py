"""Daily ETL scheduler (APScheduler, cron trigger in UTC)."""
from __future__ import annotations

import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import Settings
from .db import connect, init_warehouse
from .pipeline import run_pipeline

log = logging.getLogger("gh_etl.scheduler")


def _job(settings: Settings) -> None:
    result = run_pipeline("scheduled", settings)
    log.info("scheduled run finished: %s", result)


def _ran_today(settings: Settings) -> bool:
    with connect(settings) as conn:
        row = conn.execute(
            """SELECT 1 FROM etl.etl_run WHERE snapshot_date = (now() AT TIME ZONE 'utc')::date
               AND status IN ('success','partial') LIMIT 1"""
        ).fetchone()
    return row is not None


def start_scheduler(settings: Settings) -> None:
    init_warehouse(settings)
    sched = BlockingScheduler(timezone="UTC")
    sched.add_job(
        _job, CronTrigger(hour=settings.schedule_hour, minute=settings.schedule_minute, timezone="UTC"),
        args=[settings], id="daily_etl", max_instances=1, coalesce=True, misfire_grace_time=6 * 3600,
    )
    if settings.run_on_startup and not _ran_today(settings):
        log.info("no successful run today yet — running ETL on startup")
        sched.add_job(_job, args=[settings], id="startup_etl", max_instances=1)
    log.info("scheduler started: daily at %02d:%02d UTC", settings.schedule_hour, settings.schedule_minute)
    sched.start()
