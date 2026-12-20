-- =====================================================================
-- GitHub Open Source Trends Warehouse — schema creation
-- PostgreSQL 16
--
-- Schemas
--   stg  : raw landing zone (JSON payloads exactly as received)
--   dw   : dimensional star schema (dimensions + facts)
--   etl  : pipeline metadata (run history, events, data-quality results)
--   mart : analytical views consumed by the API and Metabase (02_views.sql)
--
-- The script is idempotent: every object uses IF NOT EXISTS.
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS stg;
CREATE SCHEMA IF NOT EXISTS dw;
CREATE SCHEMA IF NOT EXISTS etl;
CREATE SCHEMA IF NOT EXISTS mart;

-- ---------------------------------------------------------------------
-- ETL metadata
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS etl.etl_run (
    run_id               BIGSERIAL PRIMARY KEY,
    trigger_type         TEXT        NOT NULL CHECK (trigger_type IN ('scheduled','manual','cli')),
    status               TEXT        NOT NULL DEFAULT 'running'
                                     CHECK (status IN ('running','success','partial','failed','skipped')),
    snapshot_date        DATE        NOT NULL,
    started_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at          TIMESTAMPTZ,
    repos_extracted      INT         NOT NULL DEFAULT 0,
    repos_enriched       INT         NOT NULL DEFAULT 0,
    snapshots_loaded     INT         NOT NULL DEFAULT 0,
    trending_rows_loaded INT         NOT NULL DEFAULT 0,
    api_calls            INT         NOT NULL DEFAULT 0,
    rate_limit_remaining INT,
    authenticated        BOOLEAN,
    error_count          INT         NOT NULL DEFAULT 0,
    message              TEXT
);
CREATE INDEX IF NOT EXISTS ix_etl_run_started ON etl.etl_run (started_at DESC);

CREATE TABLE IF NOT EXISTS etl.etl_event (
    event_id   BIGSERIAL PRIMARY KEY,
    run_id     BIGINT      NOT NULL REFERENCES etl.etl_run(run_id) ON DELETE CASCADE,
    ts         TIMESTAMPTZ NOT NULL DEFAULT now(),
    level      TEXT        NOT NULL CHECK (level IN ('DEBUG','INFO','WARNING','ERROR')),
    step       TEXT        NOT NULL,
    message    TEXT        NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_etl_event_run ON etl.etl_event (run_id, ts);

CREATE TABLE IF NOT EXISTS etl.data_quality_result (
    check_id    BIGSERIAL PRIMARY KEY,
    run_id      BIGINT      NOT NULL REFERENCES etl.etl_run(run_id) ON DELETE CASCADE,
    check_name  TEXT        NOT NULL,
    status      TEXT        NOT NULL CHECK (status IN ('pass','warn','fail')),
    observed    NUMERIC,
    threshold   NUMERIC,
    details     TEXT,
    checked_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_dq_run ON etl.data_quality_result (run_id);

-- ---------------------------------------------------------------------
-- Staging (raw landing). Kept for lineage/auditing; one row per payload.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg.raw_repo (
    run_id        BIGINT      NOT NULL REFERENCES etl.etl_run(run_id) ON DELETE CASCADE,
    repo_id       BIGINT      NOT NULL,
    source_query  TEXT        NOT NULL,
    payload       JSONB       NOT NULL,
    extracted_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, repo_id, source_query)
);

CREATE TABLE IF NOT EXISTS stg.raw_trending (
    run_id         BIGINT      NOT NULL REFERENCES etl.etl_run(run_id) ON DELETE CASCADE,
    scope          TEXT        NOT NULL,
    rank           INT         NOT NULL,
    full_name      TEXT        NOT NULL,
    description    TEXT,
    language       TEXT,
    stars_total    INT,
    stars_gained   INT,
    extracted_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, scope, rank)
);

-- ---------------------------------------------------------------------
-- Dimensions
-- ---------------------------------------------------------------------

-- Dim_Date: conformed calendar dimension, smart key YYYYMMDD.
CREATE TABLE IF NOT EXISTS dw.dim_date (
    date_key      INT      PRIMARY KEY,          -- e.g. 20261220
    full_date     DATE     NOT NULL UNIQUE,
    year          SMALLINT NOT NULL,
    quarter       SMALLINT NOT NULL,
    month         SMALLINT NOT NULL,
    month_name    TEXT     NOT NULL,
    year_month    TEXT     NOT NULL,             -- '2026-12'
    iso_week      SMALLINT NOT NULL,
    day_of_month  SMALLINT NOT NULL,
    day_of_week   SMALLINT NOT NULL,             -- ISO: 1 = Monday
    day_name      TEXT     NOT NULL,
    is_weekend    BOOLEAN  NOT NULL
);

-- Dim_Owner: user or organization owning repositories (SCD type 1).
CREATE TABLE IF NOT EXISTS dw.dim_owner (
    owner_key     SERIAL PRIMARY KEY,            -- surrogate key
    owner_id      BIGINT NOT NULL UNIQUE,        -- GitHub natural key
    login         TEXT   NOT NULL,
    owner_type    TEXT   NOT NULL CHECK (owner_type IN ('User','Organization','Bot','Unknown')),
    avatar_url    TEXT,
    html_url      TEXT,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_dim_owner_login ON dw.dim_owner (lower(login));

-- Dim_Language: standardized primary programming language.
CREATE TABLE IF NOT EXISTS dw.dim_language (
    language_key   SERIAL PRIMARY KEY,
    language_name  TEXT NOT NULL UNIQUE,         -- canonical name ('Unknown' when GitHub reports none)
    language_family TEXT NOT NULL DEFAULT 'Other'
);

-- Dim_Repo: repository descriptive attributes (SCD type 1 — overwritten with latest values;
-- every measurable value lives in the fact tables so history is preserved there).
CREATE TABLE IF NOT EXISTS dw.dim_repo (
    repo_key          SERIAL PRIMARY KEY,
    repo_id           BIGINT NOT NULL UNIQUE,     -- GitHub natural key (stable across renames)
    full_name         TEXT   NOT NULL,
    name              TEXT   NOT NULL,
    owner_key         INT    NOT NULL REFERENCES dw.dim_owner(owner_key),
    language_key      INT    NOT NULL REFERENCES dw.dim_language(language_key),
    description       TEXT,
    html_url          TEXT   NOT NULL,
    homepage          TEXT,
    license_spdx      TEXT,                       -- NULL = no license detected
    license_name      TEXT,
    ai_category       TEXT   NOT NULL,            -- rule-based primary category (see docs/metrics.md)
    is_fork           BOOLEAN NOT NULL DEFAULT FALSE,
    is_archived       BOOLEAN NOT NULL DEFAULT FALSE,
    default_branch    TEXT,
    created_at        TIMESTAMPTZ NOT NULL,
    created_date_key  INT    REFERENCES dw.dim_date(date_key),   -- role-playing date
    pushed_at         TIMESTAMPTZ,
    gh_updated_at     TIMESTAMPTZ,
    discovered_via    TEXT   NOT NULL,            -- 'search' | 'trending'
    first_seen_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    community_checked_at TIMESTAMPTZ             -- last time issue/PR metrics were collected
);
CREATE INDEX IF NOT EXISTS ix_dim_repo_fullname ON dw.dim_repo (lower(full_name));
CREATE INDEX IF NOT EXISTS ix_dim_repo_owner    ON dw.dim_repo (owner_key);
CREATE INDEX IF NOT EXISTS ix_dim_repo_language ON dw.dim_repo (language_key);
CREATE INDEX IF NOT EXISTS ix_dim_repo_category ON dw.dim_repo (ai_category);

-- Dim_Topic + bridge: GitHub topics are multi-valued, so they are modelled as a
-- bridge (many-to-many) between Dim_Repo and Dim_Topic.
CREATE TABLE IF NOT EXISTS dw.dim_topic (
    topic_key  SERIAL PRIMARY KEY,
    topic_name TEXT NOT NULL UNIQUE,
    is_ai_topic BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS dw.bridge_repo_topic (
    repo_key  INT NOT NULL REFERENCES dw.dim_repo(repo_key) ON DELETE CASCADE,
    topic_key INT NOT NULL REFERENCES dw.dim_topic(topic_key),
    PRIMARY KEY (repo_key, topic_key)
);
CREATE INDEX IF NOT EXISTS ix_bridge_topic ON dw.bridge_repo_topic (topic_key);

-- ---------------------------------------------------------------------
-- Facts
-- ---------------------------------------------------------------------

-- Fact_Repo_Snapshot
-- GRAIN: one row per repository per calendar day (UTC) on which it was observed.
-- Periodic snapshot fact. Re-running the ETL on the same day upserts (idempotent).
CREATE TABLE IF NOT EXISTS dw.fact_repo_snapshot (
    repo_key                  INT     NOT NULL REFERENCES dw.dim_repo(repo_key),
    date_key                  INT     NOT NULL REFERENCES dw.dim_date(date_key),
    owner_key                 INT     NOT NULL REFERENCES dw.dim_owner(owner_key),
    language_key              INT     NOT NULL REFERENCES dw.dim_language(language_key),
    -- semi-additive measures (stock values at observation time)
    stars                     INT     NOT NULL CHECK (stars >= 0),
    forks                     INT     NOT NULL CHECK (forks >= 0),
    watchers                  INT     CHECK (watchers >= 0),          -- subscribers; NULL = not collected
    open_issues_and_prs       INT     NOT NULL CHECK (open_issues_and_prs >= 0), -- GitHub open_issues_count
    open_issues               INT     CHECK (open_issues >= 0),       -- issues only (PRs excluded)
    closed_issues             INT     CHECK (closed_issues >= 0),
    open_prs                  INT     CHECK (open_prs >= 0),
    merged_prs                INT     CHECK (merged_prs >= 0),
    prs_opened_30d            INT     CHECK (prs_opened_30d >= 0),
    avg_issue_resolution_hours NUMERIC(12,2),                         -- mean over recent closed-issue sample
    median_issue_resolution_hours NUMERIC(12,2),
    resolution_sample_size    INT,
    size_kb                   INT,
    -- derived growth measures (computed from the previous real observation)
    prev_snapshot_date_key    INT     REFERENCES dw.dim_date(date_key),
    star_delta                INT,                                     -- stars - stars at previous snapshot
    days_since_prev           INT,
    daily_star_growth         NUMERIC(12,2),                           -- star_delta / days_since_prev
    community_collected       BOOLEAN NOT NULL DEFAULT FALSE,
    run_id                    BIGINT  REFERENCES etl.etl_run(run_id),
    collected_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (repo_key, date_key)
);
CREATE INDEX IF NOT EXISTS ix_frs_date     ON dw.fact_repo_snapshot (date_key);
CREATE INDEX IF NOT EXISTS ix_frs_owner    ON dw.fact_repo_snapshot (owner_key, date_key);
CREATE INDEX IF NOT EXISTS ix_frs_language ON dw.fact_repo_snapshot (language_key, date_key);

-- Fact_Trending
-- GRAIN: one row per repository per day per trending list (scope = 'all' or a language page).
-- Transaction-style fact; measures come straight from github.com/trending (since=daily).
CREATE TABLE IF NOT EXISTS dw.fact_trending (
    repo_key          INT  NOT NULL REFERENCES dw.dim_repo(repo_key),
    date_key          INT  NOT NULL REFERENCES dw.dim_date(date_key),
    trending_scope    TEXT NOT NULL,              -- 'all', 'python', 'typescript', ...
    trending_rank     INT  NOT NULL CHECK (trending_rank BETWEEN 1 AND 100),
    daily_stars_gained INT CHECK (daily_stars_gained >= 0),
    stars_at_scrape   INT,
    run_id            BIGINT REFERENCES etl.etl_run(run_id),
    collected_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (repo_key, date_key, trending_scope),
    UNIQUE (date_key, trending_scope, trending_rank)
);
CREATE INDEX IF NOT EXISTS ix_ft_date ON dw.fact_trending (date_key);
