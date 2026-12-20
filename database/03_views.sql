-- =====================================================================
-- Analytical layer (schema "mart"): views and functions used by the
-- FastAPI backend and by Metabase. Re-runnable.
-- All growth figures are computed from real stored observations only:
-- a repository with a single snapshot has NULL growth, never zero.
-- =====================================================================

DROP VIEW IF EXISTS mart.v_post_trending        CASCADE;
DROP VIEW IF EXISTS mart.v_trending             CASCADE;
DROP VIEW IF EXISTS mart.v_topic_daily          CASCADE;
DROP VIEW IF EXISTS mart.v_language_daily       CASCADE;
DROP VIEW IF EXISTS mart.v_daily_totals         CASCADE;
DROP VIEW IF EXISTS mart.v_community_health     CASCADE;
DROP VIEW IF EXISTS mart.v_repo_latest          CASCADE;
DROP VIEW IF EXISTS mart.v_snapshot             CASCADE;
DROP FUNCTION IF EXISTS mart.fn_repo_growth(INT) CASCADE;

-- ---------------------------------------------------------------------
-- Flattened snapshot fact (star join) — the main Metabase "model".
-- ---------------------------------------------------------------------
CREATE VIEW mart.v_snapshot AS
SELECT d.full_date            AS snapshot_date,
       f.date_key,
       f.repo_key,
       r.full_name,
       r.name                 AS repo_name,
       r.ai_category,
       o.login                AS owner_login,
       o.owner_type,
       l.language_name,
       f.stars, f.forks, f.watchers,
       f.open_issues_and_prs, f.open_issues, f.closed_issues,
       f.open_prs, f.merged_prs, f.prs_opened_30d,
       f.avg_issue_resolution_hours, f.median_issue_resolution_hours,
       f.star_delta, f.days_since_prev, f.daily_star_growth,
       f.community_collected
FROM dw.fact_repo_snapshot f
JOIN dw.dim_date     d ON d.date_key     = f.date_key
JOIN dw.dim_repo     r ON r.repo_key     = f.repo_key
JOIN dw.dim_owner    o ON o.owner_key    = f.owner_key
JOIN dw.dim_language l ON l.language_key = f.language_key;

-- ---------------------------------------------------------------------
-- Latest state of each repository + most recent community observation.
-- ---------------------------------------------------------------------
CREATE VIEW mart.v_repo_latest AS
WITH latest AS (
    SELECT DISTINCT ON (repo_key) *
    FROM dw.fact_repo_snapshot
    ORDER BY repo_key, date_key DESC
), community AS (
    SELECT DISTINCT ON (repo_key)
           repo_key, date_key AS community_date_key, watchers, open_issues, closed_issues,
           open_prs, merged_prs, prs_opened_30d, avg_issue_resolution_hours,
           median_issue_resolution_hours, resolution_sample_size
    FROM dw.fact_repo_snapshot
    WHERE community_collected
    ORDER BY repo_key, date_key DESC
), hist AS (
    SELECT repo_key, count(*) AS snapshot_count, min(date_key) AS first_date_key
    FROM dw.fact_repo_snapshot GROUP BY repo_key
), trend AS (
    SELECT repo_key, count(DISTINCT date_key) AS trending_days,
           min(trending_rank) AS best_trending_rank, max(date_key) AS last_trending_date_key,
           max(daily_stars_gained) AS max_trending_stars_gained
    FROM dw.fact_trending GROUP BY repo_key
), topics AS (
    SELECT b.repo_key, array_agg(t.topic_name ORDER BY t.topic_name) AS topics
    FROM dw.bridge_repo_topic b JOIN dw.dim_topic t USING (topic_key)
    GROUP BY b.repo_key
)
SELECT r.repo_key, r.repo_id, r.full_name, r.name, r.description, r.html_url, r.homepage,
       r.license_spdx, r.license_name, r.ai_category, r.is_archived, r.is_fork,
       r.created_at, r.pushed_at, r.discovered_via, r.first_seen_at,
       o.owner_key, o.login AS owner_login, o.owner_type, o.avatar_url,
       l.language_key, l.language_name,
       to_date(lt.date_key::text, 'YYYYMMDD')       AS snapshot_date,
       lt.stars, lt.forks, lt.open_issues_and_prs, lt.size_kb,
       lt.star_delta, lt.days_since_prev, lt.daily_star_growth,
       c.watchers, c.open_issues, c.closed_issues, c.open_prs, c.merged_prs, c.prs_opened_30d,
       c.avg_issue_resolution_hours, c.median_issue_resolution_hours, c.resolution_sample_size,
       to_date(c.community_date_key::text, 'YYYYMMDD') AS community_date,
       CASE WHEN coalesce(c.open_issues,0) + coalesce(c.closed_issues,0) > 0
            THEN round(c.closed_issues::numeric / (c.open_issues + c.closed_issues), 4) END
                                                     AS issue_close_ratio,
       h.snapshot_count,
       to_date(h.first_date_key::text, 'YYYYMMDD')  AS first_snapshot_date,
       coalesce(t.trending_days, 0)                  AS trending_days,
       t.best_trending_rank,
       to_date(t.last_trending_date_key::text, 'YYYYMMDD') AS last_trending_date,
       t.max_trending_stars_gained,
       coalesce(tp.topics, ARRAY[]::text[])          AS topics
FROM dw.dim_repo r
JOIN latest lt          ON lt.repo_key = r.repo_key
JOIN dw.dim_owner o     ON o.owner_key = r.owner_key
JOIN dw.dim_language l  ON l.language_key = r.language_key
JOIN hist h             ON h.repo_key = r.repo_key
LEFT JOIN community c   ON c.repo_key = r.repo_key
LEFT JOIN trend t       ON t.repo_key = r.repo_key
LEFT JOIN topics tp     ON tp.repo_key = r.repo_key;

-- ---------------------------------------------------------------------
-- Community health (repositories with collected issue/PR metrics).
-- Community Health Index (0-100), documented in docs/metrics.md:
--   45 * issue_close_ratio
-- + 35 * 1 / (1 + median_resolution_days / 7)
-- + 20 * least(prs_opened_30d / 50, 1)
-- ---------------------------------------------------------------------
CREATE VIEW mart.v_community_health AS
SELECT v.*,
       round(v.median_issue_resolution_hours / 24.0, 2) AS median_resolution_days,
       round(v.avg_issue_resolution_hours / 24.0, 2)    AS avg_resolution_days,
       round((
            45 * coalesce(v.issue_close_ratio, 0)
          + 35 * CASE WHEN v.median_issue_resolution_hours IS NULL THEN 0
                      ELSE 1.0 / (1 + (v.median_issue_resolution_hours / 24.0) / 7.0) END
          + 20 * least(coalesce(v.prs_opened_30d, 0) / 50.0, 1)
       )::numeric, 1) AS health_index
FROM mart.v_repo_latest v
WHERE v.community_date IS NOT NULL;

-- ---------------------------------------------------------------------
-- Ecosystem-level daily totals.
-- stars_gained only sums repositories that have a previous observation.
-- ---------------------------------------------------------------------
CREATE VIEW mart.v_daily_totals AS
SELECT d.full_date                                  AS snapshot_date,
       count(*)                                     AS repos_observed,
       sum(f.stars)                                 AS total_stars,
       sum(f.forks)                                 AS total_forks,
       count(f.star_delta)                          AS repos_with_history,
       sum(f.star_delta)                            AS stars_gained,
       count(DISTINCT f.owner_key)                  AS owners_observed
FROM dw.fact_repo_snapshot f
JOIN dw.dim_date d ON d.date_key = f.date_key
GROUP BY d.full_date;

CREATE VIEW mart.v_language_daily AS
SELECT d.full_date AS snapshot_date, l.language_name,
       count(*)            AS repos,
       sum(f.stars)        AS total_stars,
       sum(f.forks)        AS total_forks,
       sum(f.star_delta)   AS stars_gained,
       count(f.star_delta) AS repos_with_history
FROM dw.fact_repo_snapshot f
JOIN dw.dim_date d     ON d.date_key = f.date_key
JOIN dw.dim_language l ON l.language_key = f.language_key
GROUP BY d.full_date, l.language_name;

CREATE VIEW mart.v_topic_daily AS
SELECT d.full_date AS snapshot_date, t.topic_name, t.is_ai_topic,
       count(*)            AS repos,
       sum(f.stars)        AS total_stars,
       sum(f.star_delta)   AS stars_gained,
       count(f.star_delta) AS repos_with_history
FROM dw.fact_repo_snapshot f
JOIN dw.dim_date d           ON d.date_key = f.date_key
JOIN dw.bridge_repo_topic b  ON b.repo_key = f.repo_key
JOIN dw.dim_topic t          ON t.topic_key = b.topic_key
GROUP BY d.full_date, t.topic_name, t.is_ai_topic;

-- ---------------------------------------------------------------------
-- Trending fact, flattened.
-- ---------------------------------------------------------------------
CREATE VIEW mart.v_trending AS
SELECT d.full_date AS trending_date, ft.trending_scope, ft.trending_rank,
       ft.daily_stars_gained, ft.stars_at_scrape,
       r.repo_key, r.full_name, r.description, r.html_url, r.ai_category,
       o.login AS owner_login, o.owner_type, l.language_name
FROM dw.fact_trending ft
JOIN dw.dim_date d     ON d.date_key = ft.date_key
JOIN dw.dim_repo r     ON r.repo_key = ft.repo_key
JOIN dw.dim_owner o    ON o.owner_key = r.owner_key
JOIN dw.dim_language l ON l.language_key = r.language_key;

-- ---------------------------------------------------------------------
-- Post-trending growth: average observed daily star growth before vs.
-- after a repository's first trending appearance (NULL when no real
-- observations exist on one side).
-- ---------------------------------------------------------------------
CREATE VIEW mart.v_post_trending AS
WITH first_trend AS (
    SELECT repo_key, min(date_key) AS first_trending_key,
           max(daily_stars_gained) FILTER (WHERE trending_scope = 'all') AS stars_gained_all,
           max(daily_stars_gained) AS max_stars_gained,
           min(trending_rank) AS best_rank,
           count(DISTINCT date_key) AS trending_days
    FROM dw.fact_trending GROUP BY repo_key
), growth AS (
    SELECT ft.repo_key,
           avg(f.daily_star_growth) FILTER (WHERE f.date_key <  ft.first_trending_key) AS avg_daily_growth_before,
           count(f.daily_star_growth) FILTER (WHERE f.date_key <  ft.first_trending_key) AS obs_before,
           avg(f.daily_star_growth) FILTER (WHERE f.date_key >  ft.first_trending_key) AS avg_daily_growth_after,
           count(f.daily_star_growth) FILTER (WHERE f.date_key >  ft.first_trending_key) AS obs_after
    FROM first_trend ft
    LEFT JOIN dw.fact_repo_snapshot f ON f.repo_key = ft.repo_key
    GROUP BY ft.repo_key
)
SELECT r.repo_key, r.full_name, r.ai_category, l.language_name,
       to_date(ft.first_trending_key::text, 'YYYYMMDD') AS first_trending_date,
       ft.best_rank, ft.trending_days, ft.max_stars_gained,
       round(g.avg_daily_growth_before, 2) AS avg_daily_growth_before, g.obs_before,
       round(g.avg_daily_growth_after, 2)  AS avg_daily_growth_after,  g.obs_after,
       CASE WHEN g.avg_daily_growth_before > 0 AND g.avg_daily_growth_after IS NOT NULL
            THEN round(g.avg_daily_growth_after / g.avg_daily_growth_before, 2) END AS growth_multiplier
FROM first_trend ft
JOIN growth g          ON g.repo_key = ft.repo_key
JOIN dw.dim_repo r     ON r.repo_key = ft.repo_key
JOIN dw.dim_language l ON l.language_key = r.language_key;

-- ---------------------------------------------------------------------
-- Star growth over the last p_days, measured between the first and last
-- real observation inside the window [max_snapshot - p_days, max_snapshot].
-- ---------------------------------------------------------------------
CREATE FUNCTION mart.fn_repo_growth(p_days INT DEFAULT 30)
RETURNS TABLE (repo_key INT, start_date DATE, end_date DATE, start_stars INT, end_stars INT,
               stars_gained INT, days_span INT, avg_daily_gain NUMERIC, pct_growth NUMERIC)
LANGUAGE sql STABLE AS $$
    WITH bounds AS (
        SELECT max(d.full_date) AS max_d
        FROM dw.fact_repo_snapshot f JOIN dw.dim_date d ON d.date_key = f.date_key
    ), w AS (
        SELECT f.repo_key, d.full_date, f.stars,
               row_number() OVER (PARTITION BY f.repo_key ORDER BY d.full_date)      AS rn_first,
               row_number() OVER (PARTITION BY f.repo_key ORDER BY d.full_date DESC) AS rn_last
        FROM dw.fact_repo_snapshot f
        JOIN dw.dim_date d ON d.date_key = f.date_key
        CROSS JOIN bounds b
        WHERE d.full_date BETWEEN b.max_d - p_days AND b.max_d
    )
    SELECT s.repo_key, s.full_date, e.full_date, s.stars, e.stars,
           CASE WHEN e.full_date > s.full_date THEN e.stars - s.stars END,
           (e.full_date - s.full_date),
           CASE WHEN e.full_date > s.full_date
                THEN round((e.stars - s.stars)::numeric / (e.full_date - s.full_date), 2) END,
           CASE WHEN e.full_date > s.full_date AND s.stars > 0
                THEN round(100.0 * (e.stars - s.stars) / s.stars, 3) END
    FROM w s
    JOIN w e ON e.repo_key = s.repo_key AND e.rn_last = 1
    WHERE s.rn_first = 1;
$$;
