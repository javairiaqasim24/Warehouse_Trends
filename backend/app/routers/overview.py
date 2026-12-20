"""A. Overview dashboard."""
from __future__ import annotations

from fastapi import APIRouter, Query

from ..db import fetch_all, fetch_one

router = APIRouter(prefix="/api/overview", tags=["overview"])

Days = Query(30, ge=1, le=365, description="Look-back window in days")


@router.get("")
def overview(days: int = Days) -> dict:
    fresh = fetch_one(
        """SELECT min(d.full_date) AS first_snapshot_date, max(d.full_date) AS latest_snapshot_date,
                  count(DISTINCT f.date_key) AS snapshot_days
           FROM dw.fact_repo_snapshot f JOIN dw.dim_date d ON d.date_key = f.date_key"""
    )
    last_ok = fetch_one(
        """SELECT run_id, finished_at, round(extract(epoch FROM now() - finished_at) / 3600, 1) AS hours_ago
           FROM etl.etl_run WHERE status IN ('success','partial') ORDER BY finished_at DESC LIMIT 1"""
    )
    kpis = fetch_one(
        """SELECT count(*)                                                     AS tracked_repos,
                  coalesce(sum(stars), 0)                                       AS total_stars,
                  coalesce(sum(forks), 0)                                       AS total_forks,
                  count(DISTINCT owner_key) FILTER (WHERE owner_type = 'Organization') AS active_organizations,
                  count(DISTINCT owner_key)                                     AS total_owners,
                  count(DISTINCT language_key)                                  AS languages
           FROM mart.v_repo_latest"""
    )
    growth = fetch_one(
        """SELECT sum(stars_gained) AS stars_gained, count(stars_gained) AS repos_with_history,
                  max(days_span) AS max_days_span
           FROM mart.fn_repo_growth(%s)""",
        (days,),
    )
    trending = fetch_one(
        """SELECT max(trending_date) AS latest_trending_date,
                  count(DISTINCT repo_key) FILTER (WHERE trending_date = (SELECT max(trending_date) FROM mart.v_trending))
                      AS trending_today,
                  sum(daily_stars_gained) FILTER (WHERE trending_date = (SELECT max(trending_date) FROM mart.v_trending)
                                                  AND trending_scope = 'all') AS trending_stars_today
           FROM mart.v_trending"""
    )
    categories = fetch_all(
        """SELECT ai_category, count(*) AS repos, sum(stars) AS stars
           FROM mart.v_repo_latest GROUP BY ai_category ORDER BY stars DESC"""
    )
    languages = fetch_all(
        """SELECT language_name, count(*) AS repos, sum(stars) AS stars
           FROM mart.v_repo_latest GROUP BY language_name ORDER BY repos DESC, stars DESC LIMIT 10"""
    )
    return {
        "window_days": days,
        "freshness": {**(fresh or {}), "last_successful_run": last_ok},
        "kpis": {**(kpis or {}), **(trending or {}),
                 "stars_gained": growth["stars_gained"] if growth else None,
                 "repos_with_history": growth["repos_with_history"] if growth else 0,
                 "growth_days_observed": growth["max_days_span"] if growth else None},
        "categories": categories,
        "languages": languages,
    }


@router.get("/star-growth")
def star_growth(days: int = Query(90, ge=1, le=730)) -> dict:
    rows = fetch_all(
        """SELECT snapshot_date, repos_observed, total_stars, total_forks, stars_gained, repos_with_history,
                  round(avg(stars_gained) OVER (ORDER BY snapshot_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 1)
                      AS stars_gained_ma7
           FROM mart.v_daily_totals
           WHERE snapshot_date >= (SELECT max(snapshot_date) FROM mart.v_daily_totals) - %s
           ORDER BY snapshot_date""",
        (days,),
    )
    return {"days": days, "points": rows,
            "note": "stars_gained sums real day-over-day deltas of repositories observed on consecutive snapshots; "
                    "it is empty until at least two snapshots exist."}


@router.get("/top-growing")
def top_growing(days: int = Days, limit: int = Query(10, ge=1, le=50)) -> dict:
    rows = fetch_all(
        """SELECT v.repo_key, v.full_name, v.owner_login, v.language_name, v.ai_category, v.stars,
                  g.stars_gained, g.avg_daily_gain, g.pct_growth, g.start_date, g.end_date, g.days_span
           FROM mart.fn_repo_growth(%s) g JOIN mart.v_repo_latest v ON v.repo_key = g.repo_key
           WHERE g.stars_gained IS NOT NULL
           ORDER BY g.stars_gained DESC LIMIT %s""",
        (days, limit),
    )
    if rows:
        return {"basis": "snapshots", "items": rows}
    # Not enough history yet: fall back to the real "stars today" figure from GitHub Trending.
    rows = fetch_all(
        """SELECT DISTINCT ON (t.repo_key) t.repo_key, t.full_name, t.owner_login, t.language_name, t.ai_category,
                  v.stars, t.daily_stars_gained AS stars_gained, t.trending_date AS end_date, t.trending_rank
           FROM mart.v_trending t JOIN mart.v_repo_latest v ON v.repo_key = t.repo_key
           WHERE t.trending_date = (SELECT max(trending_date) FROM mart.v_trending)
           ORDER BY t.repo_key, t.daily_stars_gained DESC NULLS LAST"""
    )
    rows = sorted(rows, key=lambda r: r["stars_gained"] or 0, reverse=True)[:limit]
    return {"basis": "trending", "items": rows}
