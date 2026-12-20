"""Post-load data-quality checks. Results are stored in etl.data_quality_result."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

import psycopg

from .load import date_key

log = logging.getLogger("gh_etl.quality")


@dataclass
class CheckResult:
    name: str
    status: str  # pass | warn | fail
    observed: float | None
    threshold: float | None
    details: str


def _scalar(conn: psycopg.Connection, sql: str, params: tuple = ()) -> float:
    row = conn.execute(sql, params).fetchone()
    return float(row[0]) if row and row[0] is not None else 0.0


def run_checks(conn: psycopg.Connection, snap: date, report: dict) -> list[CheckResult]:
    dk = date_key(snap)
    out: list[CheckResult] = []

    n = _scalar(conn, "SELECT count(*) FROM dw.fact_repo_snapshot WHERE date_key = %s", (dk,))
    out.append(CheckResult("snapshot_rows_today", "pass" if n > 0 else "fail", n, 1,
                           f"{int(n)} repository snapshots stored for {snap}"))

    dup = _scalar(conn, """SELECT count(*) FROM (SELECT repo_key FROM dw.fact_repo_snapshot
                          WHERE date_key = %s GROUP BY repo_key HAVING count(*) > 1) x""", (dk,))
    out.append(CheckResult("no_duplicate_daily_snapshots", "pass" if dup == 0 else "fail", dup, 0,
                           "grain = one row per repo per day"))

    dupdim = _scalar(conn, "SELECT count(*) - count(DISTINCT repo_id) FROM dw.dim_repo")
    out.append(CheckResult("dim_repo_unique_natural_key", "pass" if dupdim == 0 else "fail", dupdim, 0,
                           "repo_id is unique in Dim_Repo"))

    prev_n = _scalar(conn, """SELECT count(*) FROM dw.fact_repo_snapshot WHERE date_key =
                             (SELECT max(date_key) FROM dw.fact_repo_snapshot WHERE date_key < %s)""", (dk,))
    if prev_n:
        ratio = n / prev_n
        out.append(CheckResult("volume_vs_previous_snapshot", "pass" if ratio >= 0.7 else "warn",
                               round(ratio, 3), 0.7, f"today {int(n)} vs previous {int(prev_n)} rows"))

    big_drop = _scalar(conn, """SELECT count(*) FROM dw.fact_repo_snapshot WHERE date_key = %s
                               AND star_delta < 0 AND abs(star_delta) > 0.05 * (stars - star_delta)""", (dk,))
    out.append(CheckResult("no_large_star_drops", "pass" if big_drop == 0 else "warn", big_drop, 0,
                           "repos losing >5% of stars since previous snapshot"))

    bad_split = _scalar(conn, """SELECT count(*) FROM dw.fact_repo_snapshot WHERE date_key = %s
                                AND open_issues IS NOT NULL AND open_prs IS NOT NULL
                                AND open_issues + open_prs > open_issues_and_prs + 5""", (dk,))
    out.append(CheckResult("issue_pr_split_consistent", "pass" if bad_split == 0 else "warn", bad_split, 0,
                           "open_issues + open_prs must not exceed GitHub's open_issues_count"))

    cov = _scalar(conn, """SELECT 100.0 * avg(CASE WHEN community_collected THEN 1 ELSE 0 END)
                          FROM dw.fact_repo_snapshot WHERE date_key = %s""", (dk,))
    out.append(CheckResult("community_metrics_coverage_pct", "pass" if cov > 0 else "warn", round(cov, 1), None,
                           "share of today's snapshots with issue/PR metrics (rotating enrichment)"))

    trend = _scalar(conn, "SELECT count(*) FROM dw.fact_trending WHERE date_key = %s", (dk,))
    out.append(CheckResult("trending_rows_today", "pass" if trend > 0 else "warn", trend, 1,
                           "AI-related repositories found on GitHub Trending today"))

    drift = _scalar(conn, """SELECT count(*) FROM dw.fact_trending t JOIN dw.fact_repo_snapshot f
                            ON f.repo_key = t.repo_key AND f.date_key = t.date_key
                            WHERE t.date_key = %s AND t.stars_at_scrape IS NOT NULL
                            AND abs(f.stars - t.stars_at_scrape) > greatest(0.05 * f.stars, 50)""", (dk,))
    out.append(CheckResult("trending_vs_api_star_consistency", "pass" if drift == 0 else "warn", drift, 0,
                           "Trending page star count within 5% of API star count"))

    dropped = sum(v for k, v in report.items() if k.startswith("dropped_"))
    out.append(CheckResult("invalid_records_dropped", "pass" if dropped == 0 else "warn", dropped, 0,
                           f"validation report: {report}"))

    for c in out:
        log.info("dq %s: %s (observed=%s)", c.name, c.status, c.observed)
    return out


def store_checks(conn: psycopg.Connection, run_id: int, checks: list[CheckResult]) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO etl.data_quality_result (run_id, check_name, status, observed, threshold, details)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            [(run_id, c.name, c.status, c.observed, c.threshold, c.details) for c in checks],
        )
