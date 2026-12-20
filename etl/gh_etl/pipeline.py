"""ETL orchestration: extract → stage → transform → load → enrich → quality checks.

Run history and step-level events are written to the ``etl`` schema so the
dashboard can show progress, freshness and error details.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

import pandas as pd
import psycopg

from . import extract, load, quality, transform
from .config import Settings, get_settings
from .db import ETL_LOCK_ID, connect, init_warehouse, warehouse_ready
from .github_client import GitHubClient, GitHubError, RateLimitExhausted
from .logging_setup import setup_logging

log = logging.getLogger("gh_etl.pipeline")


class RunContext:
    def __init__(self, ev_conn: psycopg.Connection, run_id: int):
        self.ev_conn = ev_conn  # autocommit connection: events are visible immediately
        self.run_id = run_id
        self.errors = 0
        self.warnings = 0
        self.counts: dict[str, int] = {}

    def event(self, level: str, step: str, message: str) -> None:
        if level == "ERROR":
            self.errors += 1
        elif level == "WARNING":
            self.warnings += 1
        getattr(log, level.lower())(message, extra={"run_id": self.run_id, "step": step})
        try:
            self.ev_conn.execute(
                "INSERT INTO etl.etl_event (run_id, level, step, message) VALUES (%s,%s,%s,%s)",
                (self.run_id, level, step, message[:4000]),
            )
        except psycopg.Error:  # never let logging break the run
            log.exception("could not persist ETL event")

    def update(self, **fields: Any) -> None:
        self.counts.update({k: v for k, v in fields.items() if isinstance(v, int)})
        sets = ", ".join(f"{k} = %s" for k in fields)
        self.ev_conn.execute(f"UPDATE etl.etl_run SET {sets} WHERE run_id = %s", (*fields.values(), self.run_id))


def run_pipeline(
    trigger: str = "cli", settings: Settings | None = None, enrich_limit: int | None = None,
    skip_discovery: bool = False,
) -> dict[str, Any]:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_dir)
    snap = datetime.now(timezone.utc).date()
    t0 = time.monotonic()

    lock_conn = connect(settings, autocommit=True)
    try:
        if not warehouse_ready(lock_conn):
            log.info("warehouse not initialized; creating schema")
            init_warehouse(settings)
        got = lock_conn.execute("SELECT pg_try_advisory_lock(%s)", (ETL_LOCK_ID,)).fetchone()[0]
        if not got:
            log.warning("another ETL run holds the lock; skipping")
            return {"status": "skipped", "message": "An ETL run is already in progress."}

        # Holding the lock means no other run is alive: close out interrupted runs.
        lock_conn.execute(
            """UPDATE etl.etl_run SET status = 'failed', finished_at = now(),
                      message = coalesce(message, 'Interrupted (process stopped before completion)')
               WHERE status = 'running'"""
        )
        run_id = lock_conn.execute(
            """INSERT INTO etl.etl_run (trigger_type, snapshot_date, authenticated)
               VALUES (%s, %s, %s) RETURNING run_id""",
            (trigger, snap, settings.authenticated),
        ).fetchone()[0]
        ctx = RunContext(lock_conn, run_id)
        ctx.event("INFO", "start", f"ETL run {run_id} started (trigger={trigger}, snapshot_date={snap}, "
                                   f"authenticated={settings.authenticated})")
        client = GitHubClient(settings)
        try:
            _execute(ctx, client, settings, snap, enrich_limit, skip_discovery)
            status = "success" if ctx.errors == 0 else "partial"
            message = f"Completed in {time.monotonic() - t0:.0f}s with {ctx.errors} errors, {ctx.warnings} warnings"
        except Exception as exc:  # noqa: BLE001 — recorded and re-raised as status
            log.exception("ETL run failed")
            ctx.event("ERROR", "fatal", f"{type(exc).__name__}: {exc}")
            status, message = "failed", f"{type(exc).__name__}: {exc}"
        ctx.update(status=status, finished_at=datetime.now(timezone.utc), api_calls=client.calls,
                   rate_limit_remaining=client.remaining("core"), error_count=ctx.errors, message=message)
        ctx.event("INFO" if status != "failed" else "ERROR", "finish", f"Run {run_id} {status}: {message}")
        return {"status": status, "run_id": run_id, "message": message, **ctx.counts}
    finally:
        try:
            lock_conn.execute("SELECT pg_advisory_unlock(%s)", (ETL_LOCK_ID,))
        finally:
            lock_conn.close()


def _execute(
    ctx: RunContext, client: GitHubClient, settings: Settings, snap, enrich_limit: int | None,
    skip_discovery: bool,
) -> None:
    try:
        rl = client.refresh_rate_limits()["resources"]
        ctx.event("INFO", "rate_limit", f"core {rl['core']['remaining']}/{rl['core']['limit']}, "
                                        f"search {rl['search']['remaining']}/{rl['search']['limit']}")
    except Exception as exc:  # noqa: BLE001
        ctx.event("WARNING", "rate_limit", f"could not read rate limits: {exc}")

    with connect(settings) as conn:
        # ---------------- 1. EXTRACT (API discovery + continuity refresh)
        raw: list[tuple[str, dict]] = []
        if not skip_discovery:
            ctx.event("INFO", "extract", f"searching {len(settings.search_queries) + 3} discovery queries")
            raw = extract.search_repositories(client, settings)
        found_ids = {p["id"] for _, p in raw}
        known = conn.execute(
            "SELECT full_name, repo_id FROM dw.dim_repo WHERE NOT is_archived ORDER BY repo_key"
        ).fetchall()
        missing = [fn for fn, rid in known if rid not in found_ids]
        if missing:
            ctx.event("INFO", "extract", f"refreshing {len(missing)} tracked repos not returned by discovery")
            raw += extract.refresh_known_repositories(client, missing)
        ctx.update(repos_extracted=len({p['id'] for _, p in raw}), api_calls=client.calls)
        ctx.event("INFO", "extract", f"extracted {len(raw)} payloads / {len({p['id'] for _, p in raw})} unique repos")

        # ---------------- 2. STAGE + TRANSFORM + LOAD
        load.stage_raw_repos(conn, ctx.run_id, raw)
        records = [transform.flatten_repo(p, q) for q, p in raw]
        df, report = transform.transform_repositories(records)
        ctx.event("INFO", "transform", f"validation report: {dict(report)}")
        repo_keys = load.upsert_dimensions(conn, df)
        n_snap = load.load_snapshots(conn, df, repo_keys, snap, ctx.run_id)
        conn.commit()
        ctx.update(snapshots_loaded=n_snap)
        ctx.event("INFO", "load", f"upserted {len(repo_keys)} repos, {n_snap} snapshot rows for {snap}")

        # ---------------- 3. TRENDING (scrape → filter AI → resolve → load)
        n_trend = _trending(ctx, conn, client, settings, snap, report)
        ctx.update(trending_rows_loaded=n_trend, snapshots_loaded=_count_today(conn, snap))

        # ---------------- 4. ENRICH community metrics (rotating subset)
        limit = enrich_limit if enrich_limit is not None else settings.enrich_limit
        _enrich(ctx, conn, client, settings, snap, limit)

        # ---------------- 5. DATA QUALITY
        checks = quality.run_checks(conn, snap, report)
        quality.store_checks(conn, ctx.run_id, checks)
        conn.commit()
        for c in checks:
            if c.status == "fail":
                ctx.event("ERROR", "quality", f"check {c.name} failed: {c.details}")
            elif c.status == "warn":
                ctx.event("WARNING", "quality", f"check {c.name} warning ({c.observed}): {c.details}")
        ctx.event("INFO", "quality", f"{sum(c.status == 'pass' for c in checks)}/{len(checks)} checks passed")


def _count_today(conn: psycopg.Connection, snap) -> int:
    return conn.execute("SELECT count(*) FROM dw.fact_repo_snapshot WHERE date_key = %s",
                        (load.date_key(snap),)).fetchone()[0]


def _trending(ctx: RunContext, conn, client: GitHubClient, settings: Settings, snap, report: dict) -> int:
    scraped = extract.scrape_trending(settings.trending_scopes, settings.request_timeout)
    tdf = transform.transform_trending(scraped)
    load.stage_raw_trending(conn, ctx.run_id, tdf)
    ctx.event("INFO", "trending", f"scraped {len(tdf)} trending rows across {len(scraped)} lists")
    if tdf.empty:
        ctx.event("WARNING", "trending", "no trending rows scraped (page layout change or network issue)")
        conn.commit()
        return 0

    name_map = {fn.lower(): rk for fn, rk in conn.execute("SELECT full_name, repo_key FROM dw.dim_repo")}
    ai_mask = tdf.apply(lambda r: r.full_name.lower() in name_map or
                        extract.is_ai_related(r.description, r.full_name), axis=1)
    tdf = tdf[ai_mask]
    unknown = sorted({fn for fn in tdf["full_name"] if fn.lower() not in name_map})
    ctx.event("INFO", "trending", f"{len(tdf)} AI-related trending rows; {len(unknown)} new repos to resolve")

    new_raw, aliases = [], {}
    # Resolve through batched search (search quota) first; core API only for leftovers
    # (e.g. renamed repositories, which the core endpoint follows via redirect).
    if unknown:
        new_raw = [("trending", p) for _, p in extract.refresh_known_repositories(client, unknown)]
        resolved = {p["full_name"].lower() for _, p in new_raw}
        unknown = [fn for fn in unknown if fn.lower() not in resolved]
    for fn in unknown:
        if not client.can_spend("core"):
            ctx.event("WARNING", "trending", f"core API quota exhausted; {fn} and later new trending repos skipped")
            break
        try:
            payload = extract.fetch_repository(client, fn)
        except (RateLimitExhausted, GitHubError) as exc:
            ctx.event("WARNING", "trending", f"could not resolve {fn}: {exc}")
            continue
        if payload:
            new_raw.append(("trending", payload))
            aliases[fn.lower()] = payload["full_name"].lower()  # renamed repos redirect
    if new_raw:
        load.stage_raw_repos(conn, ctx.run_id, new_raw)
        df_new, rep2 = transform.transform_repositories(
            [transform.flatten_repo(p, q, discovered_via="trending") for q, p in new_raw]
        )
        for k, v in rep2.items():
            if k.startswith("dropped_"):
                report[k] = report.get(k, 0) + v
        keys = load.upsert_dimensions(conn, df_new)
        load.load_snapshots(conn, df_new, keys, snap, ctx.run_id)
        name_map = {fn.lower(): rk for fn, rk in conn.execute("SELECT full_name, repo_key FROM dw.dim_repo")}
        for old, new in aliases.items():
            if new in name_map:
                name_map[old] = name_map[new]
    n = load.load_trending(conn, tdf, name_map, snap, ctx.run_id)
    conn.commit()
    ctx.event("INFO", "trending", f"loaded {n} Fact_Trending rows")
    return n


def _enrich(ctx: RunContext, conn, client: GitHubClient, settings: Settings, snap, limit: int) -> None:
    if limit <= 0:
        ctx.event("INFO", "enrich", "community enrichment disabled for this run")
        return
    dk = load.date_key(snap)
    candidates = conn.execute(
        """SELECT r.repo_key, r.full_name, f.open_issues_and_prs
           FROM dw.dim_repo r
           JOIN dw.fact_repo_snapshot f ON f.repo_key = r.repo_key AND f.date_key = %s
           WHERE NOT f.community_collected
           ORDER BY EXISTS (SELECT 1 FROM dw.fact_trending t WHERE t.repo_key = r.repo_key AND t.date_key = %s) DESC,
                    r.community_checked_at NULLS FIRST, f.stars DESC
           LIMIT %s""",
        (dk, dk, limit),
    ).fetchall()
    ctx.event("INFO", "enrich", f"collecting issue/PR/watcher metrics for {len(candidates)} repositories "
                                f"(4 search calls + 1 core call each)")
    done = 0
    for repo_key, full_name, oip in candidates:
        try:
            m = extract.collect_community_metrics(client, full_name, settings.resolution_sample)
            if client.can_spend("core"):
                try:
                    detail = extract.fetch_repository(client, full_name)
                    m.watchers = detail.get("subscribers_count") if detail else None
                except RateLimitExhausted:
                    pass  # watchers stay NULL (= not collected)
            load.update_community(conn, repo_key, snap, m, oip)
            conn.commit()
            done += 1
            if done % 5 == 0:
                ctx.update(repos_enriched=done, api_calls=client.calls)
        except RateLimitExhausted as exc:
            conn.rollback()
            ctx.event("WARNING", "enrich", f"stopping enrichment after {done} repos: {exc}")
            break
        except (GitHubError, psycopg.Error, ValueError) as exc:
            conn.rollback()
            ctx.event("ERROR", "enrich", f"{full_name}: {exc}")
    ctx.update(repos_enriched=done, api_calls=client.calls)
    ctx.event("INFO", "enrich", f"community metrics collected for {done} repositories")
