"""Warehouse integrity tests: grain, keys, idempotency and no fabricated history."""
import os

import psycopg
import pytest

URL = os.environ["DATABASE_URL"]
try:
    psycopg.connect(URL, connect_timeout=3).close()
    DB_UP = True
except Exception:  # noqa: BLE001
    DB_UP = False

pytestmark = pytest.mark.skipif(not DB_UP, reason="warehouse database not reachable")


@pytest.fixture(scope="module")
def conn():
    with psycopg.connect(URL) as c:
        yield c


def scalar(conn, sql):
    return conn.execute(sql).fetchone()[0]


def test_snapshot_grain_one_row_per_repo_per_day(conn):
    assert scalar(conn, """SELECT count(*) FROM (SELECT repo_key, date_key FROM dw.fact_repo_snapshot
                           GROUP BY 1, 2 HAVING count(*) > 1) x""") == 0


def test_trending_grain(conn):
    assert scalar(conn, """SELECT count(*) FROM (SELECT date_key, trending_scope, trending_rank
                           FROM dw.fact_trending GROUP BY 1, 2, 3 HAVING count(*) > 1) x""") == 0


def test_natural_keys_unique(conn):
    assert scalar(conn, "SELECT count(*) - count(DISTINCT repo_id) FROM dw.dim_repo") == 0
    assert scalar(conn, "SELECT count(*) - count(DISTINCT owner_id) FROM dw.dim_owner") == 0


def test_first_observation_has_no_growth(conn):
    """Growth must never be fabricated: the first snapshot of every repo has NULL delta."""
    assert scalar(conn, """SELECT count(*) FROM dw.fact_repo_snapshot f
                           WHERE f.date_key = (SELECT min(date_key) FROM dw.fact_repo_snapshot g
                                               WHERE g.repo_key = f.repo_key)
                             AND (f.star_delta IS NOT NULL OR f.daily_star_growth IS NOT NULL)""") == 0


def test_star_delta_matches_previous_snapshot(conn):
    assert scalar(conn, """SELECT count(*) FROM dw.fact_repo_snapshot f
                           JOIN dw.fact_repo_snapshot p ON p.repo_key = f.repo_key
                                                        AND p.date_key = f.prev_snapshot_date_key
                           WHERE f.star_delta <> f.stars - p.stars""") == 0


def test_dim_date_covers_all_creation_dates(conn):
    assert scalar(conn, "SELECT count(*) FROM dw.dim_repo WHERE created_date_key IS NULL") == 0


def test_community_metrics_only_when_collected(conn):
    assert scalar(conn, """SELECT count(*) FROM dw.fact_repo_snapshot
                           WHERE NOT community_collected AND (closed_issues IS NOT NULL OR merged_prs IS NOT NULL)""") == 0


def test_growth_function_requires_two_observations(conn):
    assert scalar(conn, """SELECT count(*) FROM mart.fn_repo_growth(30)
                           WHERE start_date = end_date AND stars_gained IS NOT NULL""") == 0


def test_successful_run_recorded(conn):
    assert scalar(conn, "SELECT count(*) FROM etl.etl_run WHERE status IN ('success','partial')") >= 1


def test_issue_pr_split_consistent(conn):
    """open_issues is derived as open_issues_and_prs - open_prs and must stay consistent."""
    assert scalar(conn, """SELECT count(*) FROM dw.fact_repo_snapshot
                           WHERE open_issues IS NOT NULL AND open_prs IS NOT NULL
                             AND open_issues <> greatest(open_issues_and_prs - open_prs, 0)""") == 0
