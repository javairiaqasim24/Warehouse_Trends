"""B. Repository explorer: search, filter, detail and history."""
from __future__ import annotations

from datetime import date
from enum import Enum

from fastapi import APIRouter, HTTPException, Path, Query

from ..db import fetch_all, fetch_one

router = APIRouter(prefix="/api/repos", tags=["repositories"])

_NAME = r"^[\w.\-]{1,100}$"  # each parameter needs its own Path() instance


class SortField(str, Enum):
    stars = "stars"
    forks = "forks"
    stars_gained = "stars_gained"
    pct_growth = "pct_growth"
    created_at = "created_at"
    pushed_at = "pushed_at"
    full_name = "full_name"
    issue_close_ratio = "issue_close_ratio"
    trending_days = "trending_days"


class Order(str, Enum):
    asc = "asc"
    desc = "desc"


@router.get("")
def search_repos(
    q: str | None = Query(None, max_length=100, description="Search in name, owner and description"),
    language: str | None = Query(None, max_length=60),
    owner: str | None = Query(None, max_length=100),
    topic: str | None = Query(None, max_length=60),
    category: str | None = Query(None, max_length=60),
    owner_type: str | None = Query(None, pattern="^(User|Organization)$"),
    created_from: date | None = None,
    created_to: date | None = None,
    min_stars: int = Query(0, ge=0),
    days: int = Query(30, ge=1, le=365, description="Window for stars_gained"),
    sort: SortField = SortField.stars,
    order: Order = Order.desc,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
) -> dict:
    where, params = ["v.stars >= %(min_stars)s"], {"min_stars": min_stars, "days": days}
    if q:
        where.append("(v.full_name ILIKE %(q)s OR coalesce(v.description,'') ILIKE %(q)s)")
        params["q"] = f"%{q}%"
    if language:
        where.append("v.language_name = %(language)s")
        params["language"] = language
    if owner:
        where.append("lower(v.owner_login) = lower(%(owner)s)")
        params["owner"] = owner
    if topic:
        where.append("%(topic)s = ANY(v.topics)")
        params["topic"] = topic.lower()
    if category:
        where.append("v.ai_category = %(category)s")
        params["category"] = category
    if owner_type:
        where.append("v.owner_type = %(owner_type)s")
        params["owner_type"] = owner_type
    if created_from:
        where.append("v.created_at >= %(created_from)s")
        params["created_from"] = created_from
    if created_to:
        where.append("v.created_at < %(created_to)s::date + 1")
        params["created_to"] = created_to
    sort_col = {"stars_gained": "g.stars_gained", "pct_growth": "g.pct_growth"}.get(sort.value, f"v.{sort.value}")
    nulls = "NULLS LAST" if order == Order.desc else "NULLS FIRST"
    params.update(limit=page_size, offset=(page - 1) * page_size)
    cte = "WITH g AS MATERIALIZED (SELECT * FROM mart.fn_repo_growth(%(days)s)) "
    base = f"""FROM mart.v_repo_latest v LEFT JOIN g ON g.repo_key = v.repo_key
               WHERE {' AND '.join(where)}"""
    total = fetch_one(f"{cte} SELECT count(*) AS n {base}", params)["n"]
    items = fetch_all(
        f"""{cte} SELECT v.repo_key, v.full_name, v.name, v.owner_login, v.owner_type, v.avatar_url, v.description,
                   v.html_url, v.language_name, v.ai_category, v.topics, v.license_spdx, v.stars, v.forks,
                   v.watchers, v.open_issues, v.closed_issues, v.issue_close_ratio, v.created_at, v.pushed_at,
                   v.snapshot_date, v.snapshot_count, v.trending_days, v.best_trending_rank,
                   g.stars_gained, g.pct_growth, g.days_span
            {base}
            ORDER BY {sort_col} {order.value} {nulls}, v.repo_key
            LIMIT %(limit)s OFFSET %(offset)s""",
        params,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size,
            "pages": (total + page_size - 1) // page_size}


def _repo_key(owner: str, name: str) -> dict:
    row = fetch_one("SELECT * FROM mart.v_repo_latest WHERE lower(full_name) = lower(%s)", (f"{owner}/{name}",))
    if not row:
        raise HTTPException(status_code=404, detail=f"Repository {owner}/{name} is not tracked in the warehouse")
    return row


@router.get("/{owner}/{name}")
def repo_detail(owner: str = Path(..., pattern=_NAME), name: str = Path(..., pattern=_NAME)) -> dict:
    repo = _repo_key(owner, name)
    growth = {}
    for d in (1, 7, 30, 90):
        growth[f"d{d}"] = fetch_one(
            "SELECT stars_gained, avg_daily_gain, pct_growth, start_date, end_date, days_span "
            "FROM mart.fn_repo_growth(%s) WHERE repo_key = %s",
            (d, repo["repo_key"]),
        )
    ranks = fetch_one(
        """SELECT star_rank, star_dense_rank_in_language, total FROM (
               SELECT repo_key, RANK() OVER (ORDER BY stars DESC) AS star_rank,
                      DENSE_RANK() OVER (PARTITION BY language_name ORDER BY stars DESC) AS star_dense_rank_in_language,
                      count(*) OVER () AS total
               FROM mart.v_repo_latest) x WHERE repo_key = %s""",
        (repo["repo_key"],),
    )
    return {"repo": repo, "growth": growth, "ranks": ranks}


@router.get("/{owner}/{name}/history")
def repo_history(owner: str = Path(..., pattern=_NAME), name: str = Path(..., pattern=_NAME)) -> dict:
    repo = _repo_key(owner, name)
    rows = fetch_all(
        """SELECT d.full_date AS date, f.stars, f.forks, f.watchers, f.open_issues_and_prs, f.open_issues,
                  f.closed_issues, f.open_prs, f.merged_prs, f.prs_opened_30d,
                  f.avg_issue_resolution_hours, f.median_issue_resolution_hours,
                  f.star_delta, f.days_since_prev, f.daily_star_growth,
                  LAG(f.stars)  OVER w AS prev_stars,
                  LEAD(f.stars) OVER w AS next_stars,
                  round(avg(f.daily_star_growth) OVER (w ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 2) AS growth_ma7,
                  t.best_rank AS trending_rank, t.stars_gained AS trending_stars_gained
           FROM dw.fact_repo_snapshot f
           JOIN dw.dim_date d ON d.date_key = f.date_key
           LEFT JOIN (SELECT date_key, min(trending_rank) AS best_rank, max(daily_stars_gained) AS stars_gained
                      FROM dw.fact_trending WHERE repo_key = %(k)s GROUP BY date_key) t ON t.date_key = f.date_key
           WHERE f.repo_key = %(k)s
           WINDOW w AS (ORDER BY f.date_key)
           ORDER BY f.date_key""",
        {"k": repo["repo_key"]},
    )
    return {"full_name": repo["full_name"], "points": rows}


@router.get("/{owner}/{name}/trending")
def repo_trending(owner: str = Path(..., pattern=_NAME), name: str = Path(..., pattern=_NAME)) -> dict:
    repo = _repo_key(owner, name)
    rows = fetch_all(
        """SELECT trending_date, trending_scope, trending_rank, daily_stars_gained, stars_at_scrape
           FROM mart.v_trending WHERE repo_key = %s ORDER BY trending_date DESC, trending_scope""",
        (repo["repo_key"],),
    )
    return {"full_name": repo["full_name"], "appearances": rows}
