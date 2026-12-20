"""Provision Metabase through its REST API:

1. complete first-time setup (admin user) or log in,
2. register the PostgreSQL warehouse,
3. create a collection with native-SQL questions over the ``mart`` views,
4. assemble them into the "GitHub AI Ecosystem — Warehouse BI" dashboard.

Idempotent: if the dashboard already exists it is left untouched unless
``--force`` is given (then the collection's cards and dashboard are rebuilt).

Environment: MB_URL, MB_ADMIN_EMAIL, MB_ADMIN_PASSWORD, DW_HOST, DW_PORT,
DW_DB, DW_USER, DW_PASSWORD.
"""
from __future__ import annotations

import os
import sys
import time

import requests

MB = os.getenv("MB_URL", "http://localhost:3000").rstrip("/")
EMAIL = os.getenv("MB_ADMIN_EMAIL", "admin@example.com")
PASSWORD = os.getenv("MB_ADMIN_PASSWORD", "Warehouse2026!")
DW = {
    "host": os.getenv("DW_HOST", "db"),
    "port": int(os.getenv("DW_PORT", "5432")),
    "dbname": os.getenv("DW_DB", "github_dw"),
    "user": os.getenv("DW_USER", "dwbi"),
    "password": os.getenv("DW_PASSWORD", "dwbi_password"),
    "ssl": False,
}
DB_NAME = "GitHub Trends Warehouse"
COLLECTION = "GitHub AI Trends Warehouse"
DASHBOARD = "GitHub AI Ecosystem — Warehouse BI"

S = requests.Session()


def call(method: str, path: str, **kw):
    r = S.request(method, f"{MB}/api{path}", timeout=60, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
    return r.json() if r.text else None


def wait_ready() -> None:
    for _ in range(120):
        try:
            if S.get(f"{MB}/api/health", timeout=5).json().get("status") == "ok":
                return
        except Exception:
            pass
        time.sleep(5)
    raise RuntimeError("Metabase did not become healthy")


def login() -> None:
    props = call("GET", "/session/properties")
    token = props.get("setup-token")
    if token and not props.get("has-user-setup"):
        print("running first-time setup")
        res = call("POST", "/setup", json={
            "token": token,
            "user": {"email": EMAIL, "password": PASSWORD, "first_name": "Warehouse", "last_name": "Admin",
                     "site_name": "GitHub Trends Warehouse"},
            "prefs": {"site_name": "GitHub Trends Warehouse", "allow_tracking": False},
        })
        S.headers["X-Metabase-Session"] = res["id"]
    else:
        res = call("POST", "/session", json={"username": EMAIL, "password": PASSWORD})
        S.headers["X-Metabase-Session"] = res["id"]


def ensure_database() -> int:
    dbs = call("GET", "/database")
    dbs = dbs.get("data", dbs) if isinstance(dbs, dict) else dbs
    for d in dbs:
        if d["name"] == DB_NAME:
            return d["id"]
    d = call("POST", "/database", json={"engine": "postgres", "name": DB_NAME, "details": DW,
                                        "is_full_sync": True})
    print("registered warehouse database", d["id"])
    return d["id"]


def ensure_collection() -> int:
    for c in call("GET", "/collection"):
        if c.get("name") == COLLECTION and not c.get("archived"):
            return c["id"]
    return call("POST", "/collection", json={"name": COLLECTION,
                                              "description": "Star-schema BI over GitHub AI/LLM repositories"})["id"]


# (name, display, sql, visualization_settings, (col, row, size_x, size_y))
CARDS = [
    ("Tracked repositories", "scalar",
     "SELECT count(*) AS tracked_repositories FROM mart.v_repo_latest", {}, (0, 0, 6, 3)),
    ("Total stars (latest snapshot)", "scalar",
     "SELECT sum(stars) AS total_stars FROM mart.v_repo_latest", {}, (6, 0, 6, 3)),
    ("Snapshot days stored", "scalar",
     "SELECT count(DISTINCT date_key) AS snapshot_days FROM dw.fact_repo_snapshot", {}, (12, 0, 6, 3)),
    ("AI repos on Trending (latest day)", "scalar",
     "SELECT count(DISTINCT repo_key) AS trending_repos FROM mart.v_trending "
     "WHERE trending_date = (SELECT max(trending_date) FROM mart.v_trending)", {}, (18, 0, 6, 3)),

    ("Historical growth — stars gained per day (with 7-day moving average)", "line",
     """SELECT snapshot_date, stars_gained,
       round(avg(stars_gained) OVER (ORDER BY snapshot_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 1) AS moving_avg_7d
FROM mart.v_daily_totals WHERE stars_gained IS NOT NULL ORDER BY snapshot_date""",
     {"graph.dimensions": ["snapshot_date"], "graph.metrics": ["stars_gained", "moving_avg_7d"]}, (0, 3, 12, 7)),
    ("Historical growth — total stars of tracked repositories", "line",
     "SELECT snapshot_date, total_stars, repos_observed FROM mart.v_daily_totals ORDER BY snapshot_date",
     {"graph.dimensions": ["snapshot_date"], "graph.metrics": ["total_stars"]}, (12, 3, 12, 7)),

    ("Language distribution (repositories)", "bar",
     """SELECT language_name, count(*) AS repositories, sum(stars) AS stars
FROM mart.v_repo_latest GROUP BY language_name ORDER BY repositories DESC LIMIT 12""",
     {"graph.dimensions": ["language_name"], "graph.metrics": ["repositories"]}, (0, 10, 12, 7)),
    ("Organization performance — top 15 organizations by stars", "row",
     """SELECT owner_login, count(*) AS repositories, sum(stars) AS stars,
       RANK() OVER (ORDER BY sum(stars) DESC) AS star_rank
FROM mart.v_repo_latest WHERE owner_type = 'Organization'
GROUP BY owner_login ORDER BY stars DESC LIMIT 15""",
     {"graph.dimensions": ["owner_login"], "graph.metrics": ["stars"]}, (12, 10, 12, 7)),

    ("Community health by AI category (ROLLUP)", "table",
     """SELECT coalesce(ai_category, 'ALL CATEGORIES') AS ai_category, count(*) AS repos,
       round(avg(health_index), 1) AS avg_health_index,
       round(avg(median_resolution_days), 2) AS avg_median_resolution_days,
       round(100 * avg(issue_close_ratio), 1) AS avg_close_pct,
       sum(open_issues) AS open_issues, sum(closed_issues) AS closed_issues, sum(prs_opened_30d) AS prs_opened_30d
FROM mart.v_community_health GROUP BY ROLLUP (ai_category)
ORDER BY GROUPING(ai_category), avg_health_index DESC""", {}, (0, 17, 12, 7)),
    ("Issue resolution speed — repositories by median days to close", "bar",
     """SELECT CASE WHEN median_resolution_days < 1 THEN '1: < 1 day' WHEN median_resolution_days < 7 THEN '2: 1-7 days'
            WHEN median_resolution_days < 30 THEN '3: 7-30 days' WHEN median_resolution_days < 90 THEN '4: 30-90 days'
            ELSE '5: 90+ days' END AS bucket, count(*) AS repositories
FROM mart.v_community_health WHERE median_resolution_days IS NOT NULL GROUP BY 1 ORDER BY 1""",
     {"graph.dimensions": ["bucket"], "graph.metrics": ["repositories"]}, (12, 17, 12, 7)),

    ("OLAP — CUBE(language, AI category)", "table",
     """SELECT coalesce(language_name, '∑ all languages') AS language, coalesce(ai_category, '∑ all categories') AS category,
       GROUPING(language_name, ai_category) AS grouping_level, count(*) AS repos, sum(stars) AS stars
FROM mart.v_repo_latest
WHERE language_name IN (SELECT language_name FROM mart.v_repo_latest GROUP BY 1 ORDER BY count(*) DESC LIMIT 6)
GROUP BY CUBE (language_name, ai_category)
ORDER BY grouping_level, stars DESC""", {}, (0, 24, 12, 8)),
    ("OLAP — GROUPING SETS(owner type, license, owner type × category)", "table",
     """SELECT owner_type, coalesce(license_spdx, 'none') AS license, ai_category,
       GROUPING(owner_type, license_spdx, ai_category) AS grouping_id, count(*) AS repos, sum(stars) AS stars
FROM mart.v_repo_latest
GROUP BY GROUPING SETS ((owner_type), (license_spdx), (owner_type, ai_category), ())
ORDER BY grouping_id, stars DESC""", {}, (12, 24, 12, 8)),

    ("Momentum — top 20 repositories by stars gained (30 days)", "table",
     """SELECT v.full_name, v.language_name, v.ai_category, g.start_date, g.end_date, g.start_stars, g.end_stars,
       g.stars_gained, g.pct_growth, DENSE_RANK() OVER (ORDER BY g.stars_gained DESC) AS growth_rank
FROM mart.fn_repo_growth(30) g JOIN mart.v_repo_latest v USING (repo_key)
WHERE g.stars_gained IS NOT NULL ORDER BY g.stars_gained DESC LIMIT 20""", {}, (0, 32, 12, 8)),
    ("GitHub Trending — latest day", "table",
     """SELECT trending_scope, trending_rank, full_name, language_name, ai_category, daily_stars_gained
FROM mart.v_trending WHERE trending_date = (SELECT max(trending_date) FROM mart.v_trending)
ORDER BY trending_scope, trending_rank""", {}, (12, 32, 12, 8)),

    ("AI topic popularity", "row",
     """SELECT t.topic_name, count(*) AS repositories, sum(v.stars) AS stars
FROM dw.dim_topic t JOIN dw.bridge_repo_topic b USING (topic_key) JOIN mart.v_repo_latest v USING (repo_key)
WHERE t.is_ai_topic GROUP BY t.topic_name ORDER BY repositories DESC LIMIT 15""",
     {"graph.dimensions": ["topic_name"], "graph.metrics": ["repositories"]}, (0, 40, 12, 7)),
    ("Snapshot history with LAG / LEAD (window functions)", "table",
     """SELECT snapshot_date, full_name, stars,
       LAG(stars)  OVER (PARTITION BY repo_key ORDER BY snapshot_date) AS prev_stars,
       LEAD(stars) OVER (PARTITION BY repo_key ORDER BY snapshot_date) AS next_stars,
       star_delta, daily_star_growth
FROM mart.v_snapshot
WHERE repo_key IN (SELECT repo_key FROM mart.v_repo_latest ORDER BY stars DESC LIMIT 10)
ORDER BY full_name, snapshot_date""", {}, (12, 40, 12, 7)),
]


def main() -> int:
    force = "--force" in sys.argv
    wait_ready()
    login()
    db_id = ensure_database()
    try:
        call("POST", f"/database/{db_id}/sync_schema")
    except RuntimeError as exc:
        print("sync request failed (continuing):", exc)
    coll = ensure_collection()

    existing = [d for d in call("GET", "/dashboard") if d["name"] == DASHBOARD and not d.get("archived")]
    if existing and not force:
        print(f"dashboard already exists: {MB}/dashboard/{existing[0]['id']}")
        return 0
    for d in existing:
        call("PUT", f"/dashboard/{d['id']}", json={"archived": True})
    for item in call("GET", f"/collection/{coll}/items", params={"models": "card"}).get("data", []):
        call("PUT", f"/card/{item['id']}", json={"archived": True})

    dashcards = []
    for i, (name, display, sql, viz, (col, row, sx, sy)) in enumerate(CARDS):
        card = call("POST", "/card", json={
            "name": name, "display": display, "collection_id": coll, "visualization_settings": viz,
            "dataset_query": {"type": "native", "native": {"query": sql}, "database": db_id},
        })
        dashcards.append({"id": -(i + 1), "card_id": card["id"], "col": col, "row": row, "size_x": sx, "size_y": sy,
                          "parameter_mappings": [], "visualization_settings": {}})
        print("created card", card["id"], name)

    dash = call("POST", "/dashboard", json={
        "name": DASHBOARD, "collection_id": coll,
        "description": "Historical growth, language distribution, organization performance, community health "
                       "and OLAP analysis over the PostgreSQL star schema (real GitHub data).",
    })
    call("PUT", f"/dashboard/{dash['id']}", json={"dashcards": dashcards})
    print(f"dashboard ready: {MB}/dashboard/{dash['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
