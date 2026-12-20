"""C–F. Trending, language, organization, community and topic analytics,
including OLAP (CUBE / ROLLUP / GROUPING SETS) endpoints."""
from __future__ import annotations

from datetime import date
from enum import Enum

from fastapi import APIRouter, HTTPException, Path, Query

from ..db import fetch_all, fetch_one

router = APIRouter(prefix="/api", tags=["analytics"])

Days = Query(30, ge=1, le=365)


# ----------------------------------------------------------------------
# C. Trending
# ----------------------------------------------------------------------
@router.get("/trending/dates", tags=["trending"])
def trending_dates() -> dict:
    rows = fetch_all(
        """SELECT trending_date, count(*) AS rows, count(DISTINCT repo_key) AS repos,
                  array_agg(DISTINCT trending_scope) AS scopes
           FROM mart.v_trending GROUP BY trending_date ORDER BY trending_date DESC"""
    )
    return {"dates": rows}


@router.get("/trending", tags=["trending"])
def trending(
    day: date | None = Query(None, alias="date"),
    scope: str = Query("all", pattern=r"^[a-z0-9+#\-]{1,40}$"),
) -> dict:
    if day is None:
        latest = fetch_one("SELECT max(trending_date) AS d FROM mart.v_trending")
        day = latest["d"] if latest else None
    if day is None:
        return {"date": None, "scope": scope, "items": []}
    rows = fetch_all(
        """SELECT t.trending_rank, t.full_name, t.owner_login, t.description, t.language_name, t.ai_category,
                  t.daily_stars_gained, t.stars_at_scrape, t.html_url,
                  LAG(t.trending_rank) OVER (PARTITION BY t.repo_key ORDER BY t.trending_date) AS prev_rank,
                  t.trending_date
           FROM mart.v_trending t
           WHERE t.trending_scope = %(scope)s AND t.trending_date <= %(d)s""",
        {"scope": scope, "d": day},
    )
    rows = sorted((r for r in rows if r["trending_date"] == day), key=lambda r: r["trending_rank"])
    for r in rows:
        r.pop("trending_date", None)
    scopes = fetch_all(
        "SELECT trending_scope, count(*) AS n FROM mart.v_trending WHERE trending_date = %s GROUP BY 1 ORDER BY 2 DESC",
        (day,),
    )
    return {"date": day, "scope": scope, "items": rows, "scopes": scopes,
            "note": "Only AI-related repositories from each GitHub Trending list are stored; rank is the position "
                    "on the original GitHub list."}


@router.get("/trending/rank-history", tags=["trending"])
def rank_history(days: int = Days, limit: int = Query(10, ge=1, le=30)) -> dict:
    rows = fetch_all(
        """WITH recent AS (
               SELECT * FROM mart.v_trending
               WHERE trending_date >= (SELECT max(trending_date) FROM mart.v_trending) - %(days)s
           ), top AS (
               SELECT repo_key, sum(daily_stars_gained) AS gained
               FROM recent GROUP BY repo_key ORDER BY gained DESC NULLS LAST LIMIT %(limit)s
           )
           SELECT r.trending_date, r.full_name, min(r.trending_rank) AS best_rank,
                  max(r.daily_stars_gained) AS stars_gained
           FROM recent r JOIN top USING (repo_key)
           GROUP BY r.trending_date, r.full_name ORDER BY r.trending_date""",
        {"days": days, "limit": limit},
    )
    return {"days": days, "points": rows}


@router.get("/trending/summary", tags=["trending"])
def trending_summary(days: int = Query(90, ge=1, le=365)) -> dict:
    daily = fetch_all(
        """SELECT trending_date, count(DISTINCT repo_key) AS repos,
                  sum(daily_stars_gained) FILTER (WHERE trending_scope = 'all') AS stars_gained_all_list,
                  round(avg(daily_stars_gained), 1) AS avg_stars_gained
           FROM mart.v_trending
           WHERE trending_date >= (SELECT max(trending_date) FROM mart.v_trending) - %s
           GROUP BY trending_date ORDER BY trending_date""",
        (days,),
    )
    by_category = fetch_all(
        """SELECT coalesce(ai_category, 'All categories') AS ai_category, GROUPING(ai_category) AS is_total,
                  count(DISTINCT repo_key) AS repos, sum(daily_stars_gained) AS stars_gained
           FROM mart.v_trending
           WHERE trending_date >= (SELECT max(trending_date) FROM mart.v_trending) - %s
           GROUP BY ROLLUP (ai_category) ORDER BY is_total, stars_gained DESC NULLS LAST""",
        (days,),
    )
    return {"daily": daily, "by_category": by_category}


@router.get("/trending/post-trending", tags=["trending"])
def post_trending(limit: int = Query(50, ge=1, le=200)) -> dict:
    rows = fetch_all(
        "SELECT * FROM mart.v_post_trending ORDER BY first_trending_date DESC, max_stars_gained DESC NULLS LAST LIMIT %s",
        (limit,),
    )
    measurable = sum(1 for r in rows if r["obs_before"] and r["obs_after"])
    return {"items": rows, "measurable_repos": measurable,
            "note": "Growth before/after the first trending appearance uses daily_star_growth from real snapshots. "
                    "It becomes measurable once a repository has snapshots on both sides of that date."}


# ----------------------------------------------------------------------
# D. Languages + OLAP
# ----------------------------------------------------------------------
@router.get("/languages", tags=["languages"])
def languages(days: int = Days) -> dict:
    rows = fetch_all(
        """WITH g AS MATERIALIZED (SELECT * FROM mart.fn_repo_growth(%s)),
           base AS (
               SELECT v.language_name, count(*) AS repos, sum(v.stars) AS stars, sum(v.forks) AS forks,
                      round(avg(v.stars)) AS avg_stars, sum(g.stars_gained) AS stars_gained,
                      count(g.stars_gained) AS repos_with_history,
                      round(avg(h.health_index), 1) AS avg_health_index,
                      round(avg(h.median_resolution_days), 1) AS avg_median_resolution_days,
                      round(avg(h.issue_close_ratio) * 100, 1) AS avg_issue_close_pct,
                      count(h.repo_key) AS repos_with_community
               FROM mart.v_repo_latest v
               LEFT JOIN g ON g.repo_key = v.repo_key
               LEFT JOIN mart.v_community_health h ON h.repo_key = v.repo_key
               GROUP BY v.language_name)
           SELECT *, round(100.0 * repos / sum(repos) OVER (), 2) AS repo_share_pct,
                  round(100.0 * stars / sum(stars) OVER (), 2) AS star_share_pct,
                  RANK() OVER (ORDER BY stars DESC) AS star_rank
           FROM base ORDER BY stars DESC""",
        (days,),
    )
    return {"days": days, "items": rows}


@router.get("/languages/daily", tags=["languages"])
def languages_daily(days: int = Query(90, ge=1, le=730), top: int = Query(8, ge=1, le=20)) -> dict:
    rows = fetch_all(
        """WITH top AS (SELECT language_name FROM mart.v_repo_latest GROUP BY 1 ORDER BY sum(stars) DESC LIMIT %(top)s)
           SELECT snapshot_date, language_name, repos, total_stars, stars_gained
           FROM mart.v_language_daily
           WHERE language_name IN (SELECT language_name FROM top)
             AND snapshot_date >= (SELECT max(snapshot_date) FROM mart.v_language_daily) - %(days)s
           ORDER BY snapshot_date, language_name""",
        {"days": days, "top": top},
    )
    return {"points": rows}


@router.get("/olap/language-category", tags=["olap"])
def olap_language_category(top_languages: int = Query(8, ge=1, le=25)) -> dict:
    """CUBE(language, ai_category): every subtotal combination, flagged with GROUPING()."""
    rows = fetch_all(
        """WITH top AS (SELECT language_name FROM mart.v_repo_latest GROUP BY 1 ORDER BY count(*) DESC LIMIT %s),
           src AS (SELECT CASE WHEN language_name IN (SELECT language_name FROM top) THEN language_name
                               ELSE 'Other languages' END AS language_name, ai_category, stars
                   FROM mart.v_repo_latest)
           SELECT language_name, ai_category,
                  GROUPING(language_name) AS g_language, GROUPING(ai_category) AS g_category,
                  count(*) AS repos, sum(stars) AS stars
           FROM src GROUP BY CUBE (language_name, ai_category)
           ORDER BY g_language, g_category, stars DESC""",
        (top_languages,),
    )
    return {"items": rows}


@router.get("/olap/grouping-sets", tags=["olap"])
def olap_grouping_sets() -> dict:
    """GROUPING SETS: owner type, license and (owner type, category) in one pass."""
    rows = fetch_all(
        """SELECT owner_type, coalesce(license_spdx, 'No license') AS license, ai_category,
                  GROUPING(owner_type, license_spdx, ai_category) AS grouping_id,
                  count(*) AS repos, sum(stars) AS stars, round(avg(stars)) AS avg_stars
           FROM mart.v_repo_latest
           GROUP BY GROUPING SETS ((owner_type), (license_spdx), (owner_type, ai_category), ())
           ORDER BY grouping_id, stars DESC"""
    )
    return {"items": rows}


# ----------------------------------------------------------------------
# E. Owners / organizations
# ----------------------------------------------------------------------
class OwnerSort(str, Enum):
    stars = "stars"
    stars_gained = "stars_gained"
    repos = "repos"
    avg_stars = "avg_stars"


@router.get("/owners", tags=["owners"])
def owners(
    days: int = Days,
    owner_type: str | None = Query(None, pattern="^(User|Organization)$"),
    sort: OwnerSort = OwnerSort.stars,
    limit: int = Query(25, ge=1, le=200),
    min_repos: int = Query(1, ge=1),
) -> dict:
    rows = fetch_all(
        f"""WITH g AS MATERIALIZED (SELECT * FROM mart.fn_repo_growth(%(days)s)),
            agg AS (
                SELECT v.owner_login, v.owner_type, v.avatar_url, count(*) AS repos, sum(v.stars) AS stars,
                       sum(v.forks) AS forks, round(avg(v.stars)) AS avg_stars,
                       sum(g.stars_gained) AS stars_gained, round(avg(g.pct_growth), 3) AS avg_pct_growth,
                       count(g.stars_gained) AS repos_with_history, max(v.trending_days) AS max_trending_days,
                       array_agg(v.full_name ORDER BY v.stars DESC) AS top_repos,
                       mode() WITHIN GROUP (ORDER BY v.language_name) AS main_language
                FROM mart.v_repo_latest v LEFT JOIN g ON g.repo_key = v.repo_key
                WHERE (%(ot)s::text IS NULL OR v.owner_type = %(ot)s)
                GROUP BY v.owner_login, v.owner_type, v.avatar_url
                HAVING count(*) >= %(min_repos)s)
            SELECT *, RANK() OVER (ORDER BY stars DESC) AS star_rank,
                   DENSE_RANK() OVER (ORDER BY stars_gained DESC NULLS LAST) AS growth_rank
            FROM agg ORDER BY {sort.value} DESC NULLS LAST LIMIT %(limit)s""",
        {"days": days, "ot": owner_type, "limit": limit, "min_repos": min_repos},
    )
    for r in rows:
        r["top_repos"] = r["top_repos"][:5]
    by_type = fetch_all(
        """SELECT coalesce(owner_type, 'All') AS owner_type, count(DISTINCT owner_key) AS owners,
                  count(*) AS repos, sum(stars) AS stars
           FROM mart.v_repo_latest GROUP BY ROLLUP (owner_type) ORDER BY GROUPING(owner_type), stars DESC"""
    )
    return {"days": days, "items": rows, "by_type": by_type}


@router.get("/owners/{login}", tags=["owners"])
def owner_detail(login: str = Path(..., pattern=r"^[\w.\-]{1,100}$"), days: int = Days) -> dict:
    repos = fetch_all(
        """WITH g AS MATERIALIZED (SELECT * FROM mart.fn_repo_growth(%s))
           SELECT v.full_name, v.name, v.description, v.language_name, v.ai_category, v.stars, v.forks,
                  v.issue_close_ratio, v.trending_days, g.stars_gained, g.pct_growth, v.owner_type, v.avatar_url,
                  RANK() OVER (ORDER BY v.stars DESC) AS rank_in_owner
           FROM mart.v_repo_latest v LEFT JOIN g ON g.repo_key = v.repo_key
           WHERE lower(v.owner_login) = lower(%s) ORDER BY v.stars DESC""",
        (days, login),
    )
    if not repos:
        raise HTTPException(status_code=404, detail=f"Owner {login} has no tracked repositories")
    return {"login": login, "owner_type": repos[0]["owner_type"], "avatar_url": repos[0]["avatar_url"],
            "repos": repos}


# ----------------------------------------------------------------------
# F. Community health
# ----------------------------------------------------------------------
class HealthSort(str, Enum):
    health_index = "health_index"
    median_resolution_days = "median_resolution_days"
    issue_close_ratio = "issue_close_ratio"
    prs_opened_30d = "prs_opened_30d"
    merged_prs = "merged_prs"
    stars = "stars"


@router.get("/community/summary", tags=["community"])
def community_summary() -> dict:
    summary = fetch_one(
        """SELECT count(*) AS repos_with_metrics,
                  (SELECT count(*) FROM mart.v_repo_latest) AS tracked_repos,
                  sum(open_issues) AS open_issues, sum(closed_issues) AS closed_issues,
                  sum(open_prs) AS open_prs, sum(merged_prs) AS merged_prs, sum(prs_opened_30d) AS prs_opened_30d,
                  round(percentile_cont(0.5) WITHIN GROUP (ORDER BY median_resolution_days)::numeric, 2)
                      AS median_of_median_resolution_days,
                  round(avg(health_index), 1) AS avg_health_index,
                  min(community_date) AS oldest_observation, max(community_date) AS newest_observation
           FROM mart.v_community_health"""
    )
    by_category = fetch_all(
        """SELECT coalesce(ai_category, 'All categories') AS ai_category, GROUPING(ai_category) AS is_total,
                  count(*) AS repos, round(avg(health_index), 1) AS avg_health_index,
                  round(avg(median_resolution_days), 2) AS avg_median_resolution_days,
                  round(100 * avg(issue_close_ratio), 1) AS avg_close_pct,
                  sum(open_issues) AS open_issues, sum(closed_issues) AS closed_issues,
                  sum(prs_opened_30d) AS prs_opened_30d
           FROM mart.v_community_health GROUP BY ROLLUP (ai_category)
           ORDER BY is_total, avg_health_index DESC"""
    )
    buckets = fetch_all(
        """SELECT bucket, count(*) AS repos FROM (
               SELECT CASE WHEN median_resolution_days < 1 THEN '< 1 day'
                           WHEN median_resolution_days < 7 THEN '1–7 days'
                           WHEN median_resolution_days < 30 THEN '7–30 days'
                           WHEN median_resolution_days < 90 THEN '30–90 days'
                           ELSE '90+ days' END AS bucket,
                      CASE WHEN median_resolution_days < 1 THEN 1 WHEN median_resolution_days < 7 THEN 2
                           WHEN median_resolution_days < 30 THEN 3 WHEN median_resolution_days < 90 THEN 4 ELSE 5 END AS o
               FROM mart.v_community_health WHERE median_resolution_days IS NOT NULL) x
           GROUP BY bucket, o ORDER BY o"""
    )
    return {"summary": summary, "by_category": by_category, "resolution_buckets": buckets}


@router.get("/community/repos", tags=["community"])
def community_repos(
    sort: HealthSort = HealthSort.health_index,
    order: str = Query("desc", pattern="^(asc|desc)$"),
    limit: int = Query(25, ge=1, le=200),
    language: str | None = Query(None, max_length=60),
    min_closed_issues: int = Query(20, ge=0, description="Ignore repos with too few closed issues"),
) -> dict:
    rows = fetch_all(
        f"""SELECT full_name, owner_login, language_name, ai_category, stars, watchers, open_issues, closed_issues,
                   open_prs, merged_prs, prs_opened_30d, issue_close_ratio, avg_resolution_days,
                   median_resolution_days, resolution_sample_size, health_index, community_date,
                   DENSE_RANK() OVER (ORDER BY median_resolution_days ASC NULLS LAST) AS speed_rank
            FROM mart.v_community_health
            WHERE coalesce(closed_issues, 0) >= %(mci)s AND (%(lang)s::text IS NULL OR language_name = %(lang)s)
            ORDER BY {sort.value} {order} NULLS LAST LIMIT %(limit)s""",
        {"mci": min_closed_issues, "lang": language, "limit": limit},
    )
    return {"items": rows}


# ----------------------------------------------------------------------
# Topics
# ----------------------------------------------------------------------
@router.get("/topics", tags=["topics"])
def topics(days: int = Days, limit: int = Query(20, ge=1, le=100), ai_only: bool = True) -> dict:
    rows = fetch_all(
        """WITH g AS MATERIALIZED (SELECT * FROM mart.fn_repo_growth(%(days)s))
           SELECT t.topic_name, count(*) AS repos, sum(v.stars) AS stars, sum(g.stars_gained) AS stars_gained,
                  count(g.stars_gained) AS repos_with_history,
                  count(*) FILTER (WHERE v.created_at >= now() - interval '180 days') AS new_repos_180d,
                  RANK() OVER (ORDER BY count(*) DESC) AS popularity_rank
           FROM dw.dim_topic t
           JOIN dw.bridge_repo_topic b ON b.topic_key = t.topic_key
           JOIN mart.v_repo_latest v ON v.repo_key = b.repo_key
           LEFT JOIN g ON g.repo_key = v.repo_key
           WHERE (NOT %(ai)s OR t.is_ai_topic)
           GROUP BY t.topic_name
           ORDER BY repos DESC, stars DESC LIMIT %(limit)s""",
        {"days": days, "limit": limit, "ai": ai_only},
    )
    created = fetch_all(
        """WITH top AS (
               SELECT t.topic_key, t.topic_name FROM dw.dim_topic t JOIN dw.bridge_repo_topic b USING (topic_key)
               WHERE t.is_ai_topic GROUP BY 1, 2 ORDER BY count(*) DESC LIMIT 6)
           SELECT d.year, top.topic_name, count(*) AS repos_created
           FROM top JOIN dw.bridge_repo_topic b ON b.topic_key = top.topic_key
           JOIN dw.dim_repo r ON r.repo_key = b.repo_key
           JOIN dw.dim_date d ON d.date_key = r.created_date_key
           WHERE d.year >= 2018
           GROUP BY d.year, top.topic_name ORDER BY d.year, top.topic_name"""
    )
    return {"days": days, "items": rows, "created_by_year": created,
            "note": "created_by_year counts tracked repositories by their real GitHub creation year "
                    "(adoption of a topic among today's popular repositories)."}
