"""GitHub Open Source Trends Warehouse — REST API (FastAPI)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout

from .config import get_api_settings
from .db import close_pool, fetch_one, open_pool
from .routers import analytics, etl, meta, overview, repos

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    open_pool()
    yield
    close_pool()


app = FastAPI(
    title="GitHub Open Source Trends Warehouse API",
    description="Analytics over a PostgreSQL star schema of AI / LLM repositories collected from GitHub.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_api_settings().cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def _error(status: int, code: str, message: str, details=None) -> JSONResponse:
    body = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(status_code=status, content=body)


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    details = [{"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()]
    return _error(422, "validation_error", "Invalid request parameters", details)


@app.exception_handler(PoolTimeout)
async def pool_handler(_: Request, exc: PoolTimeout):
    log.error("database pool timeout: %s", exc)
    return _error(503, "database_unavailable", "The data warehouse is not reachable right now")


@app.exception_handler(psycopg.errors.QueryCanceled)
async def timeout_handler(_: Request, exc: psycopg.errors.QueryCanceled):
    log.error("query timeout: %s", exc)
    return _error(504, "query_timeout", "The analytical query took too long")


@app.exception_handler(psycopg.OperationalError)
async def db_down_handler(_: Request, exc: psycopg.OperationalError):
    log.error("database error: %s", exc)
    return _error(503, "database_unavailable", "The data warehouse is not reachable right now")


@app.exception_handler(psycopg.Error)
async def db_handler(_: Request, exc: psycopg.Error):
    log.exception("query failed")
    return _error(500, "query_failed", "The analytical query failed", type(exc).__name__)


@app.exception_handler(Exception)
async def generic_handler(_: Request, exc: Exception):
    log.exception("unhandled error")
    return _error(500, "internal_error", "Unexpected server error")


from fastapi import HTTPException as _HTTPException  # noqa: E402
from starlette.exceptions import HTTPException as StarletteHTTPException  # noqa: E402


@app.exception_handler(StarletteHTTPException)
async def http_handler(_: Request, exc: StarletteHTTPException):
    code = {404: "not_found", 409: "conflict", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
    return _error(exc.status_code, code, str(exc.detail))


@app.get("/api/health", tags=["meta"])
def health() -> dict:
    try:
        row = fetch_one("SELECT now() AS db_time, to_regclass('dw.fact_repo_snapshot') IS NOT NULL AS schema_ready")
        return {"status": "ok", "database": "ok", **row}
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(status_code=503, content={"status": "degraded", "database": f"error: {type(exc).__name__}"})


for r in (overview.router, repos.router, analytics.router, etl.router, meta.router):
    app.include_router(r)
