"""Load step: idempotent upserts into the star schema."""
from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any, Iterable

import pandas as pd
import psycopg

from .extract import CommunityMetrics
from .transform import is_ai_topic

log = logging.getLogger("gh_etl.load")


def date_key(d: date) -> int:
    return d.year * 10000 + d.month * 100 + d.day


def _none(v: Any) -> Any:
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(v, "item"):
        return v.item()
    if isinstance(v, pd.Timestamp):
        return v.to_pydatetime()
    return v


# ----------------------------------------------------------------------
# Staging
# ----------------------------------------------------------------------
def stage_raw_repos(conn: psycopg.Connection, run_id: int, raw: Iterable[tuple[str, dict]]) -> int:
    rows = [(run_id, p["id"], q, json.dumps(p)) for q, p in raw if p.get("id")]
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO stg.raw_repo (run_id, repo_id, source_query, payload)
               VALUES (%s, %s, %s, %s::jsonb) ON CONFLICT DO NOTHING""",
            rows,
        )
    return len(rows)


def stage_raw_trending(conn: psycopg.Connection, run_id: int, df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    rows = [
        (run_id, r.scope, int(r.rank), r.full_name, _none(r.description), _none(r.language),
         _none(r.stars_total), _none(r.stars_gained))
        for r in df.itertuples()
    ]
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO stg.raw_trending (run_id, scope, rank, full_name, description, language,
                                             stars_total, stars_gained)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            rows,
        )
    return len(rows)


# ----------------------------------------------------------------------
# Dimensions
# ----------------------------------------------------------------------
def upsert_dimensions(conn: psycopg.Connection, df: pd.DataFrame) -> dict[int, int]:
    """Upsert owners, languages, repos and topics. Returns {repo_id: repo_key}."""
    if df.empty:
        return {}
    with conn.cursor() as cur:
        # owners
        owners = df.drop_duplicates("owner_id")
        owner_keys: dict[int, int] = {}
        for r in owners.itertuples():
            cur.execute(
                """INSERT INTO dw.dim_owner (owner_id, login, owner_type, avatar_url, html_url)
                   VALUES (%s,%s,%s,%s,%s)
                   ON CONFLICT (owner_id) DO UPDATE
                     SET login = EXCLUDED.login, owner_type = EXCLUDED.owner_type,
                         avatar_url = EXCLUDED.avatar_url, html_url = EXCLUDED.html_url,
                         updated_at = now()
                   RETURNING owner_key""",
                (int(r.owner_id), r.owner_login, r.owner_type, _none(r.owner_avatar_url), _none(r.owner_html_url)),
            )
            owner_keys[int(r.owner_id)] = cur.fetchone()[0]

        # languages
        lang_keys: dict[str, int] = {}
        for r in df.drop_duplicates("language").itertuples():
            cur.execute(
                """INSERT INTO dw.dim_language (language_name, language_family) VALUES (%s,%s)
                   ON CONFLICT (language_name) DO UPDATE SET language_family = EXCLUDED.language_family
                   RETURNING language_key""",
                (r.language, r.language_family),
            )
            lang_keys[r.language] = cur.fetchone()[0]

        # repos (SCD type 1)
        repo_keys: dict[int, int] = {}
        for r in df.itertuples():
            created = _none(r.created_at)
            cur.execute(
                """INSERT INTO dw.dim_repo (repo_id, full_name, name, owner_key, language_key, description,
                        html_url, homepage, license_spdx, license_name, ai_category, is_fork, is_archived,
                        default_branch, created_at, created_date_key, pushed_at, gh_updated_at, discovered_via)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (repo_id) DO UPDATE SET
                        full_name = EXCLUDED.full_name, name = EXCLUDED.name,
                        owner_key = EXCLUDED.owner_key, language_key = EXCLUDED.language_key,
                        description = EXCLUDED.description, html_url = EXCLUDED.html_url,
                        homepage = EXCLUDED.homepage, license_spdx = EXCLUDED.license_spdx,
                        license_name = EXCLUDED.license_name, ai_category = EXCLUDED.ai_category,
                        is_fork = EXCLUDED.is_fork, is_archived = EXCLUDED.is_archived,
                        default_branch = EXCLUDED.default_branch, pushed_at = EXCLUDED.pushed_at,
                        gh_updated_at = EXCLUDED.gh_updated_at, last_seen_at = now()
                   RETURNING repo_key""",
                (
                    int(r.repo_id), r.full_name, r.name, owner_keys[int(r.owner_id)], lang_keys[r.language],
                    _none(r.description), r.html_url, _none(r.homepage), _none(r.license_spdx),
                    _none(r.license_name), r.ai_category, bool(r.is_fork), bool(r.is_archived),
                    _none(r.default_branch), created, date_key(created.date()) if created else None,
                    _none(r.pushed_at), _none(r.gh_updated_at), r.discovered_via,
                ),
            )
            repo_keys[int(r.repo_id)] = cur.fetchone()[0]

        # topics via bridge table (current topic set replaces the previous one)
        all_topics = sorted({t for ts in df["topics"] for t in ts})
        topic_keys: dict[str, int] = {}
        for t in all_topics:
            cur.execute(
                """INSERT INTO dw.dim_topic (topic_name, is_ai_topic) VALUES (%s,%s)
                   ON CONFLICT (topic_name) DO UPDATE SET is_ai_topic = EXCLUDED.is_ai_topic
                   RETURNING topic_key""",
                (t, is_ai_topic(t)),
            )
            topic_keys[t] = cur.fetchone()[0]
        keys = list(repo_keys.values())
        cur.execute("DELETE FROM dw.bridge_repo_topic WHERE repo_key = ANY(%s)", (keys,))
        cur.executemany(
            "INSERT INTO dw.bridge_repo_topic (repo_key, topic_key) VALUES (%s,%s) ON CONFLICT DO NOTHING",
            [(repo_keys[int(r.repo_id)], topic_keys[t]) for r in df.itertuples() for t in r.topics],
        )
    return repo_keys


# ----------------------------------------------------------------------
# Fact_Repo_Snapshot
# ----------------------------------------------------------------------
def load_snapshots(
    conn: psycopg.Connection, df: pd.DataFrame, repo_keys: dict[int, int], snap: date, run_id: int
) -> int:
    """Upsert one snapshot row per repository for ``snap``.

    Growth is derived from the latest *earlier* real observation; with no
    earlier observation the growth columns stay NULL (never fabricated)."""
    if df.empty:
        return 0
    dk = date_key(snap)
    keys = [repo_keys[int(r)] for r in df["repo_id"]]
    with conn.cursor() as cur:
        cur.execute(
            """SELECT DISTINCT ON (f.repo_key) f.repo_key, f.date_key, f.stars, d.full_date
               FROM dw.fact_repo_snapshot f JOIN dw.dim_date d ON d.date_key = f.date_key
               WHERE f.repo_key = ANY(%s) AND f.date_key < %s
               ORDER BY f.repo_key, f.date_key DESC""",
            (keys, dk),
        )
        prev = {row[0]: row[1:] for row in cur.fetchall()}
        cur.execute("SELECT owner_key, owner_id FROM dw.dim_owner")
        owner_map = {oid: ok for ok, oid in cur.fetchall()}
        cur.execute("SELECT language_name, language_key FROM dw.dim_language")
        lang_map = dict(cur.fetchall())

        rows = []
        for r in df.itertuples():
            rk = repo_keys[int(r.repo_id)]
            p = prev.get(rk)
            prev_key = star_delta = days = growth = None
            if p:
                prev_key, prev_stars, prev_date = p
                days = (snap - prev_date).days
                star_delta = int(r.stars) - int(prev_stars)
                growth = round(star_delta / days, 2) if days > 0 else None
            rows.append((
                rk, dk, owner_map[int(r.owner_id)], lang_map[r.language], int(r.stars), int(r.forks),
                _none(r.watchers), int(r.open_issues_and_prs), _none(r.size_kb),
                prev_key, star_delta, days, growth, run_id,
            ))
        cur.executemany(
            """INSERT INTO dw.fact_repo_snapshot (repo_key, date_key, owner_key, language_key, stars, forks,
                    watchers, open_issues_and_prs, size_kb, prev_snapshot_date_key, star_delta,
                    days_since_prev, daily_star_growth, run_id)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (repo_key, date_key) DO UPDATE SET
                    owner_key = EXCLUDED.owner_key, language_key = EXCLUDED.language_key,
                    stars = EXCLUDED.stars, forks = EXCLUDED.forks,
                    watchers = COALESCE(EXCLUDED.watchers, dw.fact_repo_snapshot.watchers),
                    open_issues_and_prs = EXCLUDED.open_issues_and_prs, size_kb = EXCLUDED.size_kb,
                    -- open_issues is derived (open_issues_and_prs - open_prs): keep it consistent
                    -- when a same-day re-run refreshes the combined count but not the PR count
                    open_issues = CASE WHEN dw.fact_repo_snapshot.open_prs IS NULL
                                       THEN dw.fact_repo_snapshot.open_issues
                                       ELSE greatest(EXCLUDED.open_issues_and_prs - dw.fact_repo_snapshot.open_prs, 0) END,
                    prev_snapshot_date_key = EXCLUDED.prev_snapshot_date_key,
                    star_delta = EXCLUDED.star_delta, days_since_prev = EXCLUDED.days_since_prev,
                    daily_star_growth = EXCLUDED.daily_star_growth,
                    run_id = EXCLUDED.run_id, collected_at = now()""",
            rows,
        )
    return len(rows)


def update_community(
    conn: psycopg.Connection, repo_key: int, snap: date, m: CommunityMetrics, open_issues_and_prs: int
) -> None:
    """Attach issue / PR metrics to today's snapshot row of a repository."""
    open_issues = None
    if m.open_prs is not None:
        open_issues = max(open_issues_and_prs - m.open_prs, 0)
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE dw.fact_repo_snapshot SET
                    watchers = COALESCE(%s, watchers), open_issues = %s, closed_issues = %s, open_prs = %s,
                    merged_prs = %s, prs_opened_30d = %s, avg_issue_resolution_hours = %s,
                    median_issue_resolution_hours = %s, resolution_sample_size = %s,
                    community_collected = TRUE
               WHERE repo_key = %s AND date_key = %s""",
            (m.watchers, open_issues, m.closed_issues, m.open_prs, m.merged_prs, m.prs_opened_30d,
             m.avg_resolution_hours, m.median_resolution_hours, m.resolution_sample_size,
             repo_key, date_key(snap)),
        )
        cur.execute("UPDATE dw.dim_repo SET community_checked_at = now() WHERE repo_key = %s", (repo_key,))


# ----------------------------------------------------------------------
# Fact_Trending
# ----------------------------------------------------------------------
def load_trending(
    conn: psycopg.Connection, df: pd.DataFrame, repo_keys_by_name: dict[str, int], snap: date, run_id: int
) -> int:
    """Replace the day's rows for each scraped scope (idempotent per day+scope)."""
    if df.empty:
        return 0
    dk = date_key(snap)
    loaded = 0
    with conn.cursor() as cur:
        for scope, part in df.groupby("scope"):
            cur.execute("DELETE FROM dw.fact_trending WHERE date_key = %s AND trending_scope = %s", (dk, scope))
            rows = [
                (repo_keys_by_name[r.full_name.lower()], dk, scope, int(r.rank), _none(r.stars_gained),
                 _none(r.stars_total), run_id)
                for r in part.itertuples()
                if r.full_name.lower() in repo_keys_by_name
            ]
            cur.executemany(
                """INSERT INTO dw.fact_trending (repo_key, date_key, trending_scope, trending_rank,
                        daily_stars_gained, stars_at_scrape, run_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (repo_key, date_key, trending_scope) DO NOTHING""",
                rows,
            )
            loaded += len(rows)
    return loaded
