"""G. Data management: ETL status, history, details and manual refresh."""
from __future__ import annotations

import logging
import threading

from fastapi import APIRouter, HTTPException, Path, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..config import get_api_settings
from ..db import fetch_all, fetch_one

router = APIRouter(prefix="/api/etl", tags=["etl"])
log = logging.getLogger("api.etl")

ETL_LOCK_ID = 74_210_001  # must match gh_etl.db.ETL_LOCK_ID
_thread: threading.Thread | None = None


def _lock_held() -> bool:
    row = fetch_one(
        """SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND objid = %s
                          AND classid = 0 AND granted) AS held""",
        (ETL_LOCK_ID,),
    )
    return bool(row and row["held"])


@router.get("/status")
def status() -> dict:
    last = fetch_one("SELECT * FROM etl.etl_run ORDER BY run_id DESC LIMIT 1")
    last_ok = fetch_one(
        "SELECT * FROM etl.etl_run WHERE status IN ('success','partial') ORDER BY finished_at DESC LIMIT 1"
    )
    fresh = fetch_one(
        """SELECT max(d.full_date) AS latest_snapshot_date, min(d.full_date) AS first_snapshot_date,
                  count(DISTINCT f.date_key) AS snapshot_days,
                  (now() AT TIME ZONE 'utc')::date - max(d.full_date) AS days_since_latest_snapshot
           FROM dw.fact_repo_snapshot f JOIN dw.dim_date d ON d.date_key = f.date_key"""
    )
    counts = fetch_one(
        """SELECT (SELECT count(*) FROM dw.dim_repo) AS dim_repo, (SELECT count(*) FROM dw.dim_owner) AS dim_owner,
                  (SELECT count(*) FROM dw.dim_language) AS dim_language, (SELECT count(*) FROM dw.dim_topic) AS dim_topic,
                  (SELECT count(*) FROM dw.dim_date) AS dim_date,
                  (SELECT count(*) FROM dw.fact_repo_snapshot) AS fact_repo_snapshot,
                  (SELECT count(*) FROM dw.fact_trending) AS fact_trending,
                  (SELECT count(*) FROM stg.raw_repo) AS stg_raw_repo,
                  (SELECT count(*) FROM etl.etl_run) AS etl_runs"""
    )
    quality = []
    if last_ok:
        quality = fetch_all(
            "SELECT check_name, status, observed, threshold, details FROM etl.data_quality_result "
            "WHERE run_id = %s ORDER BY check_id",
            (last_ok["run_id"],),
        )
    running = _lock_held()
    freshness = "unknown"
    if fresh and fresh["days_since_latest_snapshot"] is not None:
        d = fresh["days_since_latest_snapshot"]
        freshness = "fresh" if d == 0 else "stale" if d <= 2 else "outdated"
    return {
        "running": running,
        "last_run": last,
        "last_successful_run": last_ok,
        "freshness": {**(fresh or {}), "state": freshness},
        "row_counts": counts,
        "quality_checks": quality,
        "github_authenticated": get_api_settings().github_authenticated,
        "schedule": "Daily at 02:00 UTC (APScheduler in the etl container)",
    }


@router.get("/runs")
def runs(limit: int = Query(20, ge=1, le=200)) -> dict:
    return {"items": fetch_all("SELECT * FROM etl.etl_run ORDER BY run_id DESC LIMIT %s", (limit,))}


@router.get("/runs/{run_id}")
def run_detail(run_id: int = Path(..., ge=1), level: str | None = Query(None, pattern="^(INFO|WARNING|ERROR)$")) -> dict:
    run = fetch_one("SELECT * FROM etl.etl_run WHERE run_id = %s", (run_id,))
    if not run:
        raise HTTPException(status_code=404, detail=f"ETL run {run_id} not found")
    events = fetch_all(
        """SELECT ts, level, step, message FROM etl.etl_event
           WHERE run_id = %s AND (%s::text IS NULL OR level = %s) ORDER BY event_id""",
        (run_id, level, level),
    )
    quality = fetch_all(
        "SELECT check_name, status, observed, threshold, details FROM etl.data_quality_result "
        "WHERE run_id = %s ORDER BY check_id",
        (run_id,),
    )
    return {"run": run, "events": events, "quality_checks": quality}


class RunRequest(BaseModel):
    enrich_limit: int | None = Field(None, ge=0, le=500, description="Repos to enrich with issue/PR metrics")
    skip_discovery: bool = Field(False, description="Only refresh repositories already tracked")


def _worker(req: RunRequest) -> None:
    try:
        from gh_etl.pipeline import run_pipeline

        result = run_pipeline("manual", enrich_limit=req.enrich_limit, skip_discovery=req.skip_discovery)
        log.info("manual ETL finished: %s", result)
    except Exception:  # noqa: BLE001
        log.exception("manual ETL crashed")


@router.post("/run", status_code=202)
def trigger_run(req: RunRequest | None = None) -> JSONResponse:
    global _thread
    req = req or RunRequest()
    if _lock_held() or (_thread is not None and _thread.is_alive()):
        raise HTTPException(status_code=409, detail="An ETL run is already in progress")
    _thread = threading.Thread(target=_worker, args=(req,), name="manual-etl", daemon=True)
    _thread.start()
    return JSONResponse(status_code=202, content={"status": "started", "message": "ETL run started in background",
                                                  "request": req.model_dump()})
