-- =====================================================================
-- GitHub Open Source Trends Warehouse — OLAP / BI analytical queries
--
-- Answers the project's seven analytical questions using ROLLUP, CUBE,
-- GROUPING SETS, window functions (LAG, LEAD, RANK, DENSE_RANK, moving
-- averages) and CTEs. Every query reads only stored observations; queries
-- that depend on growth return rows only once >= 2 daily snapshots exist.
--
-- Run:  psql -U dwbi -d github_dw -f database/04_olap_queries.sql
-- =====================================================================

-- ---------------------------------------------------------------------
-- Q1. Which AI repositories are gaining or losing momentum?
-- Momentum = average daily star growth over the last 7 days compared with
-- the 7 days before (LAG over weekly buckets). CTE + window functions.
-- ---------------------------------------------------------------------
WITH bounds AS (
    SELECT max(snapshot_date) AS max_d FROM mart.v_snapshot
), weekly AS (
    SELECT s.repo_key, s.full_name,
           CASE WHEN s.snapshot_date >  b.max_d - 7  THEN 'current_week'
                WHEN s.snapshot_date >  b.max_d - 14 THEN 'previous_week' END AS period,
           avg(s.daily_star_growth) AS avg_daily_growth,
           count(s.daily_star_growth) AS observations
    FROM mart.v_snapshot s CROSS JOIN bounds b
    WHERE s.snapshot_date > b.max_d - 14 AND s.daily_star_growth IS NOT NULL
    GROUP BY 1, 2, 3
), paired AS (
    SELECT repo_key, full_name, period, avg_daily_growth,
           LAG(avg_daily_growth) OVER (PARTITION BY repo_key ORDER BY period DESC) AS prev_week_growth
    FROM weekly
)
SELECT full_name,
       round(avg_daily_growth, 2)  AS stars_per_day_this_week,
       round(prev_week_growth, 2)  AS stars_per_day_prev_week,
       round(avg_daily_growth - prev_week_growth, 2) AS momentum_change,
       CASE WHEN avg_daily_growth > prev_week_growth * 1.2 THEN 'accelerating'
            WHEN avg_daily_growth < prev_week_growth * 0.8 THEN 'decelerating'
            ELSE 'steady' END AS momentum,
       RANK() OVER (ORDER BY avg_daily_growth - prev_week_growth DESC) AS momentum_rank
FROM paired
WHERE period = 'current_week' AND prev_week_growth IS NOT NULL
ORDER BY momentum_rank
LIMIT 25;

-- Same question with only the latest two snapshots (works from day 2):
SELECT full_name, snapshot_date, stars,
       LAG(stars)  OVER w AS prev_stars,
       stars - LAG(stars) OVER w AS delta,
       LEAD(stars) OVER w AS next_stars,
       DENSE_RANK() OVER (PARTITION BY snapshot_date ORDER BY star_delta DESC NULLS LAST) AS daily_gain_rank
FROM mart.v_snapshot
WINDOW w AS (PARTITION BY repo_key ORDER BY snapshot_date)
ORDER BY snapshot_date DESC, daily_gain_rank
LIMIT 25;

-- ---------------------------------------------------------------------
-- Q2. Which programming languages dominate the AI ecosystem?
-- ROLLUP gives per-language rows plus a grand total; RANK orders them.
-- ---------------------------------------------------------------------
SELECT coalesce(language_name, '== ALL LANGUAGES ==') AS language,
       GROUPING(language_name)                       AS is_total,
       count(*)                                      AS repositories,
       sum(stars)                                    AS stars,
       -- the ROLLUP grand-total row equals the sum of all languages
       round(100.0 * sum(stars) / max(CASE WHEN GROUPING(language_name) = 1 THEN sum(stars) END) OVER (), 2)
                                                     AS star_share_pct,
       RANK() OVER (PARTITION BY GROUPING(language_name) ORDER BY sum(stars) DESC) AS star_rank
FROM mart.v_repo_latest
GROUP BY ROLLUP (language_name)
ORDER BY is_total, stars DESC;

-- CUBE: language x AI category with all subtotals.
SELECT coalesce(language_name, '∑') AS language, coalesce(ai_category, '∑') AS ai_category,
       GROUPING(language_name, ai_category) AS grouping_level,   -- 0 cell, 1 row total, 2 col total, 3 grand total
       count(*) AS repositories, sum(stars) AS stars
FROM mart.v_repo_latest
GROUP BY CUBE (language_name, ai_category)
ORDER BY grouping_level, stars DESC;

-- ---------------------------------------------------------------------
-- Q3. Which organizations maintain the fastest-growing repositories?
-- ---------------------------------------------------------------------
WITH g AS MATERIALIZED (SELECT * FROM mart.fn_repo_growth(30))
SELECT v.owner_login, v.owner_type,
       count(*)                            AS repositories,
       sum(v.stars)                        AS stars,
       sum(g.stars_gained)                 AS stars_gained_30d,
       round(avg(g.pct_growth), 3)         AS avg_pct_growth,
       DENSE_RANK() OVER (ORDER BY sum(g.stars_gained) DESC NULLS LAST) AS growth_rank,
       RANK()       OVER (ORDER BY sum(v.stars) DESC)                   AS size_rank
FROM mart.v_repo_latest v
LEFT JOIN g ON g.repo_key = v.repo_key
WHERE v.owner_type = 'Organization'
GROUP BY v.owner_login, v.owner_type
ORDER BY growth_rank
LIMIT 20;

-- GROUPING SETS: owner type, license and owner type x category in one pass.
SELECT owner_type, coalesce(license_spdx, 'none') AS license, ai_category,
       GROUPING(owner_type, license_spdx, ai_category) AS grouping_id,
       count(*) AS repositories, sum(stars) AS stars
FROM mart.v_repo_latest
GROUP BY GROUPING SETS ((owner_type), (license_spdx), (owner_type, ai_category), ())
ORDER BY grouping_id, stars DESC;

-- ---------------------------------------------------------------------
-- Q4. How does repository growth change after appearing on Trending?
-- ---------------------------------------------------------------------
SELECT full_name, first_trending_date, best_rank, trending_days, max_stars_gained,
       avg_daily_growth_before, obs_before, avg_daily_growth_after, obs_after, growth_multiplier
FROM mart.v_post_trending
ORDER BY growth_multiplier DESC NULLS LAST, max_stars_gained DESC;

-- Day-by-day trajectory around the first trending day (event study, t = days from trending).
WITH ft AS (SELECT repo_key, min(trending_date) AS t0 FROM mart.v_trending GROUP BY repo_key)
SELECT (s.snapshot_date - ft.t0)        AS day_offset,
       count(*)                         AS repos,
       round(avg(s.daily_star_growth), 2) AS avg_daily_star_growth
FROM mart.v_snapshot s JOIN ft ON ft.repo_key = s.repo_key
WHERE s.daily_star_growth IS NOT NULL AND s.snapshot_date BETWEEN ft.t0 - 14 AND ft.t0 + 14
GROUP BY 1 ORDER BY 1;

-- ---------------------------------------------------------------------
-- Q5. Which repositories resolve issues most efficiently?
-- ---------------------------------------------------------------------
SELECT full_name, language_name, closed_issues, open_issues,
       round(issue_close_ratio * 100, 1) AS close_pct,
       median_resolution_days, avg_resolution_days, resolution_sample_size,
       health_index,
       DENSE_RANK() OVER (ORDER BY median_resolution_days)            AS speed_rank,
       RANK()       OVER (PARTITION BY ai_category ORDER BY health_index DESC) AS health_rank_in_category
FROM mart.v_community_health
WHERE closed_issues >= 50 AND resolution_sample_size >= 20
ORDER BY speed_rank
LIMIT 25;

-- ---------------------------------------------------------------------
-- Q6. Which AI topics are becoming more popular over time?
-- (a) adoption by repository creation year with a 3-year moving average,
-- (b) daily stars gained per topic once history accumulates.
-- ---------------------------------------------------------------------
WITH per_year AS (
    SELECT t.topic_name, d.year, count(*) AS repos_created
    FROM dw.dim_topic t
    JOIN dw.bridge_repo_topic b ON b.topic_key = t.topic_key
    JOIN dw.dim_repo r          ON r.repo_key = b.repo_key
    JOIN dw.dim_date d          ON d.date_key = r.created_date_key
    WHERE t.is_ai_topic AND d.year >= 2018
    GROUP BY t.topic_name, d.year
)
SELECT topic_name, year, repos_created,
       round(avg(repos_created) OVER (PARTITION BY topic_name ORDER BY year ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 1)
           AS moving_avg_3y,
       repos_created - LAG(repos_created) OVER (PARTITION BY topic_name ORDER BY year) AS yoy_change
FROM per_year
WHERE topic_name IN (SELECT topic_name FROM per_year GROUP BY 1 ORDER BY sum(repos_created) DESC LIMIT 10)
ORDER BY topic_name, year;

SELECT snapshot_date, topic_name, repos, stars_gained,
       round(avg(stars_gained) OVER (PARTITION BY topic_name ORDER BY snapshot_date
                                     ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 1) AS stars_gained_ma7
FROM mart.v_topic_daily
WHERE is_ai_topic AND stars_gained IS NOT NULL
ORDER BY topic_name, snapshot_date;

-- ---------------------------------------------------------------------
-- Q7. Which repositories demonstrate consistent long-term growth?
-- Consistency = share of observed days with positive growth and low
-- coefficient of variation of daily growth (needs >= 7 observations).
-- ---------------------------------------------------------------------
WITH obs AS (
    SELECT repo_key, full_name, daily_star_growth
    FROM mart.v_snapshot WHERE daily_star_growth IS NOT NULL
), stats AS (
    SELECT repo_key, full_name,
           count(*)                                         AS observations,
           avg(daily_star_growth)                           AS mean_growth,
           stddev_samp(daily_star_growth)                   AS sd_growth,
           avg(CASE WHEN daily_star_growth > 0 THEN 1 ELSE 0 END) AS positive_day_share
    FROM obs GROUP BY repo_key, full_name
    HAVING count(*) >= 7
)
SELECT full_name, observations,
       round(mean_growth, 2) AS avg_stars_per_day,
       round(sd_growth / nullif(mean_growth, 0), 2) AS coefficient_of_variation,
       round(100 * positive_day_share, 1) AS pct_days_growing,
       RANK() OVER (ORDER BY positive_day_share DESC, sd_growth / nullif(mean_growth, 0)) AS consistency_rank
FROM stats
WHERE mean_growth > 0
ORDER BY consistency_rank
LIMIT 25;
