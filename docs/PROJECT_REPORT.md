# GitHub Open Source Trends Warehouse
## Tracking the AI and LLM Open-Source Ecosystem
### Data Warehousing and Business Intelligence — Semester Project Report

---

## 1. Introduction

Open-source AI software changes faster than almost any other part of the software ecosystem. New
agent frameworks, retrieval (RAG) toolkits and inference engines appear weekly and can collect
thousands of GitHub stars in a few days. GitHub only shows the *current* state of a repository, and
the Trending page only shows *today*. Neither answers questions about change over time: which projects
are accelerating, whether a Trending appearance has lasting effects, or which communities maintain
their projects well.

This project builds a **data warehouse** that observes these repositories every day and keeps every
observation. A **business-intelligence layer** (OLAP SQL, a REST API, an analytics dashboard and
Metabase) turns that history into answers.

### 1.1 Objectives
1. Collect real data on LLM, RAG, AI agent, generative AI and AI tooling repositories from the GitHub
   REST API and GitHub Trending.
2. Build a modular, observable, idempotent Python ETL pipeline that runs daily.
3. Model the data as a dimensional star schema with clearly defined grain in PostgreSQL.
4. Answer seven analytical questions with OLAP SQL (ROLLUP, CUBE, GROUPING SETS, window functions).
5. Deliver the results through a FastAPI backend, a React dashboard and a Metabase dashboard.
6. Never fabricate data. Unavailable metrics are labelled as such and growth comes only from real
   observations.

---

## 2. System architecture

![ETL architecture](etl_architecture.png)

| Component | Responsibility | Container |
|---|---|---|
| PostgreSQL 16 | warehouse (`stg`, `dw`, `etl`, `mart` schemas) + Metabase metadata DB | `db` |
| `gh_etl` + APScheduler | daily extraction, transformation, loading, quality checks | `etl` |
| FastAPI | analytical REST API; manual ETL trigger | `api` |
| React + nginx | analytics dashboard; reverse proxy for `/api` | `web` |
| Metabase | self-service BI dashboard over `mart` views | `metabase` (+ `metabase-setup`) |

A single command (`start.bat`, i.e. `docker compose up -d --build`) starts the whole system.

---

## 3. Data collection

### 3.1 Sources
| Source | Used for |
|---|---|
| `GET /search/repositories` | discovery by topic, stars, forks, language, topics, license, owner, dates |
| `GET /search/issues` with `is:issue` / `is:pr` | closed issues and resolution-time sample, open PRs, merged PRs, PRs opened in the last 30 days |
| `GET /repos/{owner}/{repo}` | watchers (`subscribers_count`) and resolving renamed repositories |
| `github.com/trending[/<language>]?since=daily` | trending rank and "stars today" |

### 3.2 Scope
Fifteen discovery queries cover the five requested areas: `topic:llm`, `large-language-models`, `rag`,
`retrieval-augmented-generation`, `ai-agents`, `ai-agent`, `generative-ai`, `genai`, `llmops`,
`llm-inference`, `mcp`, `llm-framework` (≥ 1,000 stars), plus three *emerging* queries for repositories
created in the last 120 days with ≥ 200 stars. Five Trending lists are scraped (`all`, `python`,
`typescript`, `jupyter-notebook`, `rust`). Only AI-related entries are kept, using a keyword filter on
name and description.

### 3.3 Robustness
* **Authentication** via the `GITHUB_TOKEN` environment variable. The pipeline also works anonymously
  with reduced coverage.
* **Pagination** (100 per page, configurable page count) for discovery queries.
* **Rate limits:** per-resource quota tracking from response headers, proactive throttling of search
  calls (2.1 s authenticated / 6.2 s anonymous), waits until reset, honours `Retry-After` for secondary
  limits, and raises `RateLimitExhausted` when the wait would exceed a configurable maximum. The
  pipeline then *degrades*: it skips optional calls and logs a warning instead of failing.
* **Retries** with exponential backoff for network errors and HTTP 5xx.
* **Duplicate prevention** at three levels: pandas de-duplication by `repo_id`, unique natural keys in
  the dimensions, and primary keys and upserts in the facts.
* **Continuity:** repositories tracked earlier but missing from today's search results are re-observed
  in batches of 20 through OR-ed `repo:` qualifiers (one search call per batch). A 422 response caused
  by a renamed repository is isolated by recursive splitting.

---

## 4. ETL pipeline

| Step | Module | Highlights |
|---|---|---|
| Extract | `extract.py`, `github_client.py` | API discovery, continuity refresh, Trending scrape (BeautifulSoup) |
| Stage | `load.stage_raw_*` | raw JSON payloads in `stg.raw_repo` / `stg.raw_trending` for lineage |
| Transform | `transform.py` (pandas) | validation (required fields, name pattern, negative counts, timestamps), missing-value handling, UTC timestamps, language standardization + family, topic normalization, de-duplication keeping the freshest record, rule-based AI category |
| Load | `load.py` (psycopg) | SCD-1 dimension upserts returning surrogate keys; bridge refresh; snapshot upsert with growth derived from the previous *real* snapshot; Trending day+scope replacement |
| Enrich | `pipeline._enrich` | issue/PR/watcher metrics for a rotating subset (trending today first, then least recently checked) |
| Quality | `quality.py` | 9–10 checks stored in `etl.data_quality_result` |

**Idempotency:** the snapshot fact upserts on `(repo_key, date_key)`. Community values use `COALESCE`,
so a later run without enrichment cannot erase earlier values. The derived `open_issues` is recomputed
whenever a re-run refreshes GitHub's combined open count. The pipeline was run three times on
2026-12-20: #1 anonymous (CLI), #2 anonymous (manual, from the dashboard), #3 authenticated (manual,
with a GitHub token). Each re-run updated the same 1,576 snapshot rows and produced no duplicates.
**History** is never deleted.

| Run | Trigger | GitHub auth | Snapshots | Trending rows | Repos enriched | API calls | Duration | Result |
|---|---|---|---|---|---|---|---|---|
| #1 | CLI | anonymous | 1,553 | 23 | 25 | 124 | 16 min | success, 0 errors |
| #2 | manual | anonymous | 1,576 | 48 | 10 | 76 | 9 min | success, 0 errors |
| #3 | manual | token | 1,576 | 48 | 150 | 776 | 36 min | success, 0 errors, 1 quality warning (fixed, see § 9) |

**Observability:** every run is a row in `etl.etl_run` (trigger, status, counts, API calls, remaining
quota, error count). Step-level events go to `etl.etl_event` and appear live in the dashboard.
Structured JSON logs go to stdout and a rotating `logs/etl.log`. A PostgreSQL advisory lock guarantees
that only one run (scheduled or manual) executes at a time. Runs left as *running* by a killed process
are closed as failed when the next run starts.

**Scheduling:** APScheduler in the `etl` container runs the job daily at 02:00 UTC (cron trigger,
`coalesce`, 6-hour misfire grace). On start-up it catches up if today has no successful run. The
dashboard's *Run ETL now* button calls `POST /api/etl/run`, which starts the same pipeline in a
background thread (HTTP 202, or 409 if a run is in progress).

**Data-quality checks:** snapshot rows today > 0; no duplicate snapshots (grain); unique `repo_id`;
volume ≥ 70 % of the previous snapshot; no star drop > 5 %; issue/PR split consistent with
`open_issues_count`; community-metric coverage; trending rows present; Trending star count within 5 %
of the API; invalid-record count from the transform report.

---

## 5. Data warehouse design

![ERD](erd.png)

### 5.1 Fact tables and grain
| Fact | Type | Grain | Key |
|---|---|---|---|
| `fact_repo_snapshot` | periodic snapshot | one repository × one UTC day | PK (`repo_key`, `date_key`) |
| `fact_trending` | event / transaction | one repository × one day × one Trending list | PK (`repo_key`, `date_key`, `trending_scope`); UK (`date_key`, `trending_scope`, `trending_rank`) |

Measures in `fact_repo_snapshot` are **semi-additive**: stars, forks and issue counts are stock values.
They can be summed across repositories but not across days. `star_delta` is fully additive across
days, which is why ecosystem growth sums deltas instead of differencing totals.

### 5.2 Dimensions
* **`dim_repo`** — surrogate `repo_key`; natural key `repo_id`, which survives renames. SCD type 1:
  descriptive attributes are overwritten, while all history lives in the facts.
* **`dim_owner`** — users and organizations (`owner_type`).
* **`dim_language`** — standardized primary language with a language family.
* **`dim_date`** — smart key `YYYYMMDD`, pre-populated for 2008–2032. It is used role-playing for the
  snapshot date, the previous-snapshot date and the repository creation date.
* **`dim_topic` + `bridge_repo_topic`** — GitHub topics are multi-valued, so a bridge table resolves
  the many-to-many relationship.

The fact row also carries `owner_key` and `language_key`, recording the language *at observation
time*. A repository whose primary language changes therefore keeps correct historical attribution.

### 5.3 Supporting schemas
`stg` (raw landing), `etl` (run metadata, events, quality) and `mart` (analytical views:
`v_repo_latest`, `v_snapshot`, `v_daily_totals`, `v_language_daily`, `v_topic_daily`, `v_trending`,
`v_post_trending`, `v_community_health`, and the function `fn_repo_growth(days)`).

### 5.4 Indexing
Primary keys on all tables, unique constraints on natural keys, B-tree indexes on fact foreign keys and
date (`(date_key)`, `(owner_key, date_key)`, `(language_key, date_key)`), on `lower(full_name)` and
`lower(login)` for case-insensitive lookups, and on `ai_category`.

---

## 6. OLAP and analytical questions

All queries are in `database/04_olap_queries.sql`. They are exposed through the API and Metabase.

| # | Question | Technique |
|---|---|---|
| Q1 | Which repositories gain or lose momentum? | CTE, weekly buckets, **LAG**, **RANK**; day-level **LAG/LEAD** + **DENSE_RANK** |
| Q2 | Which languages dominate? | **ROLLUP** with shares and RANK; **CUBE**(language, category) |
| Q3 | Which organizations maintain the fastest-growing repositories? | `fn_repo_growth`, **DENSE_RANK** / RANK; **GROUPING SETS** (owner type, license, owner type × category) |
| Q4 | How does growth change after Trending? | `v_post_trending` before/after averages; event-study around day 0 |
| Q5 | Which repositories resolve issues most efficiently? | DENSE_RANK by median resolution, RANK within category |
| Q6 | Which AI topics are becoming more popular? | adoption by creation year with a **3-year moving average** and LAG year-over-year; daily stars per topic with a **7-day moving average** |
| Q7 | Which repositories grow consistently? | CTE statistics: share of positive days, coefficient of variation, RANK |

### 6.1 Findings from the first collection (snapshot 2026-12-20)

The warehouse holds **1,576 repositories** with **24.7 million stars**, owned by **1,336 owners**
(**738 organizations**), across 32 languages and 5,349 distinct topics.

* **Languages (Q2):** Python dominates with 41.1 % of repositories and 38.1 % of stars. TypeScript is
  second (19.7 % of repositories) but holds a *larger share of stars (25.7 %)*, meaning TypeScript AI
  projects are on average more starred. That fits the rise of agent tooling and MCP servers in the
  JavaScript ecosystem. Rust (7.2 %), JavaScript (6.7 %), Jupyter Notebook (4.8 %) and Go (4.3 %)
  follow.
* **Categories:** with the priority-ordered rules, *AI Agents* is by far the largest category
  (995 repositories, 18.4 M stars). The topics `ai-agents`, `mcp` (405 repositories) and `claude-code`
  (295 repositories) are among the ten most frequent AI topics, behind only `llm` (758). The agentic
  wave dominates the 2026 ecosystem.
* **Topic adoption (Q6):** 676 of the tracked repositories were created in 2026, against 254 in 2025
  and 222 in 2024. Most popular AI repositories today are very young, which matches the fast turnover
  this project was designed to measure.
* **Organizations (Q3):** Microsoft maintains the most stars among organizations (19 repositories,
  ≈ 496 k stars), followed by deepseek-ai, NousResearch, datawhalechina, HKUDS, n8n-io, firecrawl,
  huggingface and langchain-ai. Organizations own 57 % of the repositories and 61 % of the stars.
* **Licensing (GROUPING SETS):** MIT (636) and Apache-2.0 (512) dominate. 252 repositories have no
  detectable license.
* **Trending (Q4):** 48 AI-related entries were captured across the five Trending lists. On the overall
  list, *Leonxlnx/cinetic* gained 1,368 stars in a day.
* **Community health (Q5):** 185 repositories have issue and PR metrics after the three runs. Together
  they have 508,194 closed and 102,484 open issues (an 80.3 % average close ratio), 121,571 open and
  693,111 merged pull requests, and 139,623 pull requests opened in the last 30 days. The median of
  per-repository median issue-resolution times is **8.5 days**, but the spread is wide: 33 repositories
  resolve completed issues in under a day, while 12 take more than 90 days.
  * Among large projects (≥ 500 closed issues), the fastest resolvers are *ardia-browser/ardia* and
    *siyuan-note/siyuan* (median ≈ 1 hour), followed by *stablyai/orca*, *yetone/magpie* and
    *paperless-ngx/paperless-ngx* (≈ 3 hours).
  * The highest Community Health Index scores belong to *siyuan-note/siyuan* (99.7), *paperless-ngx*
    (99.3) and *open-webui/open-webui* (98.3).
  * By category (ROLLUP), RAG projects score highest on average (74.3) and Generative AI lowest (61.4,
    median resolution ≈ 124 days).
  * By language, JavaScript (76.1) and TypeScript (74.6) projects are the healthiest; Jupyter Notebook
    repositories, mostly tutorials and research code, are the slowest (≈ 115 days).
  * Coverage is still 11.7 % of tracked repositories. The rotating enrichment extends it by 150
    repositories per day.

Growth-based answers (Q1 momentum, Q3 growth ranking, Q4 before/after multipliers, Q7 consistency) need
at least two daily snapshots, and multi-week analyses need weeks of history. These queries are
implemented and tested. Today they correctly return *no rows* instead of invented values, and they fill
in automatically as the scheduler accumulates snapshots.

---

## 7. Business-intelligence applications

### 7.1 REST API (FastAPI)
About 30 endpoints across overview, repositories (search, filters, sort, pagination, detail, history,
trending), trending, languages, OLAP, owners, community, topics, ETL management and metadata.
Features: `psycopg_pool` connection pooling with a statement timeout, Pydantic/Enum input validation,
environment-based configuration, gzip, CORS, and a consistent JSON error envelope (404 not found,
409 ETL already running, 422 validation, 503 database unavailable, 504 query timeout). OpenAPI docs are
at `/docs`.

### 7.2 Analytics dashboard (React + TypeScript + Tailwind + Recharts)
A pastel design (lavender, soft pink, cream, mint) with rounded cards, soft shadows, entrance
animations (reduced-motion aware), a responsive sidebar or mobile drawer, and a light/dark mode toggle.
Chart colours use a categorical palette checked with a colour-vision-deficiency validator for both
modes. Every chart has a table view as an accessible alternative.

| Page | Content |
|---|---|
| Overview | KPI tiles (tracked repos, total stars, stars gained in window, trending today, active organizations, history depth), daily star growth with 7-day MA, language distribution, AI categories, top-growing repositories, today's Trending |
| Repository Explorer | free-text search, language/category/topic/owner/owner-type/created-date filters, sortable paginated table (URL-synced) |
| Repository detail | stats, growth windows (1/7/30/90 d), star history, daily growth + MA, LAG history table, Trending appearances |
| Trending | daily ranking per list and date, rank change vs previous appearance, stars by category (ROLLUP), rank history, post-trending analysis |
| Languages & Topics | distribution (repos/stars share), leaderboard with RANK, growth and health; **interactive CUBE matrix**; growth by language; topic adoption; topic ranking |
| Organizations | ROLLUP totals by owner type, top owners, growth rankings (RANK / DENSE_RANK), repository comparison per owner, GROUPING SETS |
| Community Health | resolution-time distribution, open vs closed issues by category, PR activity, health leaderboard |
| Data Management | last successful run, freshness, history depth, API mode, manual refresh with validated options, row counts, run history, live run log, data-quality results, metric definitions |

Empty states explain *why* a figure is not available (for example "needs ≥ 2 daily snapshots") instead
of showing zeros.

### 7.3 Metabase
`metabase/setup_metabase.py` provisions Metabase through its REST API. It completes setup, registers the
warehouse, and creates 16 native-SQL questions in a collection and the dashboard **"GitHub AI Ecosystem
— Warehouse BI"**: KPIs, historical growth (with moving average), total stars over time, language
distribution, organization performance, community health (ROLLUP), resolution speed, OLAP CUBE, GROUPING
SETS, momentum, latest Trending, AI topic popularity and LAG/LEAD snapshot history. All 16 questions
were executed successfully against the warehouse.

---

## 8. Data accuracy

* Only real observations are stored. The first snapshot of a repository has `NULL` growth, enforced by
  a test.
* `star_delta = stars − stars(previous snapshot)`, also checked by a test.
* Issues and pull requests are separated with search qualifiers. GitHub's mixed `open_issues_count` is
  kept as its own column.
* Watchers come from `subscribers_count`, because the Search API's `watchers_count` merely repeats the
  star count.
* Metrics outside the daily enrichment subset are `NULL` and labelled "n/a" or "not collected". Their
  observation date is shown.
* Freshness (latest snapshot date and age of the last successful run) appears in the header of every
  page.
* All formulas are documented in `docs/metrics.md` and on the Data Management page.

---

## 9. Testing and verification

| Area | Verification |
|---|---|
| Unit (offline) | language standardization, category rules, validation/drop rules, de-duplication, watcher handling, Trending HTML parsing (fixture), AI relevance filter |
| API integration | every endpoint returns 200; pagination and sort order; filters; 404/422 envelopes; repository detail/history (LAG of first row is NULL); CUBE cell sum = grand total = tracked repositories |
| Warehouse integrity | snapshot and trending grain; unique natural keys; no fabricated growth; delta consistency; creation-date coverage; community metrics only when collected; growth function needs two observations |
| End-to-end | three real ETL runs on the same day (CLI, manual anonymous, manual authenticated): idempotent; manual-run validation (422), concurrency guard (409); scheduler start-up skip when today is complete; SPA deep links through nginx; proxy survives API restarts; all Metabase questions executed |

`python -m pytest tests -q` → **43 passed**.

Testing found and fixed these defects:
1. A filtered repository search exceeded the statement timeout because the growth function was being
   re-evaluated inside a nested loop. It is now materialized in a CTE (15 s → 1.7 s).
2. A shared FastAPI `Path` object bound the owner value to both route parameters.
3. PostgreSQL `NUMERIC` values reached the dashboard as JSON strings, which broke chart scales. They
   are now loaded as floats.
4. New trending repositories were resolved through the core API and skipped when its quota ran out.
   They are now resolved through batched searches.
5. nginx cached the API container's IP and returned 502 after the API was recreated. It now resolves
   through Docker DNS at request time.
6. Run #3 raised the `issue_pr_split_consistent` warning for 2 repositories. A same-day re-run had
   refreshed GitHub's combined open count without recomputing the derived `open_issues` (for example
   110 combined, 74 open PRs, 47 stale open issues). The loader now recomputes it. Six affected rows
   were corrected, and a regression test enforces `open_issues = open_issues_and_prs − open_prs`. This
   is an example of the quality checks doing their job: the run log keeps the warning as an honest
   record of what happened.

---

## 10. Limitations and future work

* **History depth:** growth analytics mature with time. Real historical star counts could be
  back-filled from the stargazers API (`starred_at`) or GH Archive `WatchEvent`s. That was deliberately
  left out to keep every stored number a direct observation.
* **Search caps:** GitHub Search returns at most 1,000 results per query and limits anonymous clients
  to 10 searches per minute. More granular queries (for example star ranges) and a token raise coverage.
* **Category rules** are priority-ordered keyword rules. Because AI agent and MCP topics are widespread,
  "AI Agents" absorbs many multi-purpose repositories. A topic-weighted or ML-based classifier would be
  more precise; the bridge table already supports multi-category analysis by topic.
* **SCD type 2** for `dim_repo` (description, license, owner transfers) would add attribute history.
* **Trending** is scraped HTML and can break if GitHub changes the page. The parser is isolated, covered
  by a fixture test, and a zero-row scrape raises a quality warning.

---

## 11. How to run

See `README.md`. In short: install Docker Desktop, optionally put a `GITHUB_TOKEN` in `.env`, run
`start.bat`, and open http://localhost:8080 (dashboard), http://localhost:8000/docs (API) and
http://localhost:3000 (Metabase).
