# GitHub Open Source Trends Warehouse
### Tracking the AI and LLM Open-Source Ecosystem

An end-to-end **data warehouse and business-intelligence application**. It collects real GitHub
repository data about Large Language Models, RAG, AI agents, generative AI and AI tooling every day,
stores it in a PostgreSQL **star schema**, and analyses it with OLAP SQL, a FastAPI REST API,
a React analytics dashboard and Metabase.

![ETL architecture](docs/etl_architecture.png)

| Layer | Technology |
|---|---|
| Collection / ETL | Python 3.12 · requests · BeautifulSoup · pandas · psycopg 3 · APScheduler |
| Warehouse | PostgreSQL 16: `stg` (landing), `dw` (star schema), `etl` (metadata), `mart` (views) |
| API | FastAPI · psycopg_pool · Pydantic validation |
| Dashboard | React 18 · TypeScript · Tailwind CSS · Recharts (pastel light + dark theme) |
| BI tool | Metabase (auto-provisioned dashboard) |
| Deployment | Docker Compose (5 services + one-shot Metabase provisioning) |

---

## Dashboard

Screenshots of the React dashboard (`http://localhost:8080`), taken on 20 Dec 2026 with real data from the
first snapshot day. Growth charts show an explanatory placeholder until a second daily snapshot exists:
growth is only ever computed from real consecutive observations, never estimated.

![Overview page](docs/screenshots/overview.png)

| | |
|---|---|
| **Repository Explorer**: search, filter and sort all tracked repositories<br>[![Repository Explorer](docs/screenshots/explorer.png)](docs/screenshots/explorer.png) | **Repository detail**: per-repo stats, growth windows, star history<br>[![Repository detail](docs/screenshots/repo-detail.png)](docs/screenshots/repo-detail.png) |
| **Trending**: daily GitHub Trending ranks, ROLLUP by category, post-trending growth<br>[![Trending](docs/screenshots/trending.png)](docs/screenshots/trending.png) | **Languages & Topics**: leaderboard, CUBE matrix of language × AI category<br>[![Languages & Topics](docs/screenshots/languages.png)](docs/screenshots/languages.png) |
| **Organizations**: owner rankings and GROUPING SETS by owner type, license, category<br>[![Organizations](docs/screenshots/organizations.png)](docs/screenshots/organizations.png) | **Community Health**: issue resolution time, issues vs. PRs, health leaderboard<br>[![Community Health](docs/screenshots/community.png)](docs/screenshots/community.png) |
| **Data Management**: ETL run history, data-quality checks, logs, manual refresh<br>[![Data Management](docs/screenshots/data-management.png)](docs/screenshots/data-management.png) | **Dark mode**: every page has a light and a dark theme<br>[![Overview in dark mode](docs/screenshots/overview-dark.png)](docs/screenshots/overview-dark.png) |

---

## 1. Quick start (Windows)

**Prerequisites:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) running with WSL 2.
Nothing else is needed. Python and Node run inside containers.

```powershell
# from the project folder
.\start.bat
```

`start.bat` (which calls `start.ps1`) will:
1. start Docker Desktop if needed,
2. create `.env` from `.env.example` if missing,
3. build and start all containers,
4. wait for the API and open the dashboard.

| Service | URL |
|---|---|
| Analytics dashboard | http://localhost:8080 |
| REST API + OpenAPI docs | http://localhost:8000/docs |
| Metabase | http://localhost:3000 (`admin@example.com` / `MB_ADMIN_PASSWORD` from `.env`) |
| PostgreSQL | `localhost:5433`, database `github_dw`, user `dwbi` |

On first start the **etl** container runs a collection immediately if today has no snapshot. Without a
token this takes about 15 minutes. After that it runs **daily at 02:00 UTC**. Follow it with
`docker compose logs -f etl`, or watch the *Data Management* page.

Stop everything with `stop.bat` (`docker compose down`). The data stays in the `pgdata` volume.
`docker compose down -v` deletes the warehouse.

### Recommended: add a GitHub token
Create a token at <https://github.com/settings/tokens>. A classic token with **no scopes** is enough for
public data. Put it in `.env`:

```
GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxx
```

Then run `docker compose up -d`. Without a token GitHub allows 60 core requests per hour and 10 search
requests per minute. The pipeline handles this, but it enriches only 25 repositories a day with issue
and PR metrics instead of 150.

### Running without Docker (optional)
```powershell
# PostgreSQL must be reachable at DATABASE_URL (see .env)
pip install -r backend\requirements.txt
$env:PYTHONPATH="etl"; python -m gh_etl init-db      # schema + Dim_Date + views
$env:PYTHONPATH="etl"; python -m gh_etl run          # one ETL run
$env:PYTHONPATH="etl"; python -m gh_etl schedule     # daily scheduler (blocking)
cd backend; $env:PYTHONPATH="..\etl"; uvicorn app.main:app --port 8000
cd frontend; npm install; npm run dev                # http://localhost:5173 (proxies /api)
```

---

## 2. Project structure

```
├── database/
│   ├── 01_schema.sql          star schema, staging, ETL metadata, keys, indexes
│   ├── 02_dim_date.sql        warehouse initialization (Dim_Date 2008-2032, Unknown language)
│   ├── 03_views.sql           mart views + fn_repo_growth()
│   ├── 04_olap_queries.sql    ROLLUP / CUBE / GROUPING SETS / window-function analysis (7 questions)
│   └── 05_metabase_db.sql     Metabase application database
├── etl/gh_etl/
│   ├── config.py              environment-based settings
│   ├── github_client.py       auth, throttling, rate limits, retries
│   ├── extract.py             Search/Repos/Issues API + Trending scraper
│   ├── transform.py           pandas cleaning, validation, standardization, dedupe, classification
│   ├── load.py                idempotent upserts into dimensions and facts
│   ├── quality.py             data-quality checks
│   ├── pipeline.py            orchestration, run history, advisory lock
│   ├── scheduler.py           APScheduler daily job
│   └── __main__.py            CLI: init-db | run | schedule
├── backend/app/               FastAPI (routers: overview, repos, analytics, etl, meta)
├── frontend/src/              React + TypeScript dashboard (7 pages + repository detail)
├── metabase/setup_metabase.py Metabase provisioning through its REST API
├── tests/                     pytest: transform unit tests, API + warehouse integration tests
├── docs/                      ERD, ETL architecture, metric definitions, project report
├── docker-compose.yml · .env.example · start.bat · start.ps1 · stop.bat
```

---

## 3. Data warehouse

![ERD](docs/erd.png)

* **Fact_Repo_Snapshot** (`dw.fact_repo_snapshot`). Grain: *one row per repository per UTC day*.
  Periodic snapshot with stars, forks, watchers, open/closed issues, PR activity, resolution time and
  derived growth. PK `(repo_key, date_key)`.
* **Fact_Trending** (`dw.fact_trending`). Grain: *one row per repository per day per Trending list*.
  PK `(repo_key, date_key, trending_scope)`, unique `(date_key, trending_scope, trending_rank)`.
* **Dimensions:** `dim_repo`, `dim_owner`, `dim_language`, `dim_date`, plus `dim_topic` with
  `bridge_repo_topic` for multi-valued topics. Surrogate serial keys; GitHub ids are unique natural keys;
  descriptive attributes use SCD type 1 (every measurable value is historized in the facts).
* **Idempotent loading:** re-running on the same day updates that day's rows (`ON CONFLICT … DO UPDATE`).
  Earlier days are never touched or deleted.

Table names are lower-case in PostgreSQL (`dim_repo` = *Dim_Repo*, etc.).

---

## 4. REST API (selection)

| Endpoint | Purpose |
|---|---|
| `GET /api/overview?days=30` | KPIs, freshness, category and language breakdown |
| `GET /api/overview/star-growth` · `/top-growing` | daily growth (MA7) and top-growing repositories |
| `GET /api/repos?q=&language=&topic=&category=&owner=&created_from=&sort=&page=` | search, filter, sort, paginate |
| `GET /api/repos/{owner}/{name}` · `/history` · `/trending` | repository analytics, LAG/LEAD history, trending appearances |
| `GET /api/trending` · `/dates` · `/summary` · `/rank-history` · `/post-trending` | trending analytics |
| `GET /api/languages` · `/languages/daily` · `/olap/language-category` · `/olap/grouping-sets` | language analytics + OLAP |
| `GET /api/owners` · `/owners/{login}` | organization rankings (RANK / DENSE_RANK) |
| `GET /api/community/summary` · `/community/repos` | community health |
| `GET /api/topics` | AI topic popularity and adoption |
| `GET /api/etl/status` · `/etl/runs` · `/etl/runs/{id}` · `POST /api/etl/run` | data management + manual refresh |
| `GET /api/meta/filters` · `/meta/metrics` | filter values and metric definitions |

Errors always use `{"error": {"code", "message", "details?"}}` with status 404, 409, 422, 503 or 504.

---

## 5. Data accuracy rules

* All values come from the GitHub REST API or the GitHub Trending page. **Nothing is simulated.**
* Growth (`star_delta`, `daily_star_growth`, windowed `stars_gained`) is computed **only between two
  real stored observations**. With a single snapshot, growth is `NULL` and the UI says so. It is never
  shown as zero or estimated.
* Issues and pull requests are separated with `is:issue` / `is:pr` search qualifiers.
  GitHub's `open_issues_count`, which mixes both, is stored separately as `open_issues_and_prs`.
* Metrics that were not collected (for example watchers or issue metrics for repositories outside the
  day's enrichment subset) are `NULL` and shown as "n/a" or "not collected".
* Snapshot dates and freshness are shown in the header and on the Data Management page.
* Metric formulas: [docs/metrics.md](docs/metrics.md). They are also on the Data Management page.

---

## 6. Testing

```powershell
pip install -r backend\requirements.txt
python -m pytest tests -q
```

* `tests/test_transform.py` runs offline: language standardization, categorization, validation, dedupe,
  and Trending HTML parsing against a saved fixture.
* `tests/test_api.py` covers every endpoint, pagination, sorting, filters, 404/422 errors and OLAP
  cube consistency.
* `tests/test_warehouse.py` checks grain, unique natural keys, that the first observation has no
  fabricated growth, that delta = stars − previous stars, and that metrics only appear when collected.

Integration tests skip automatically when the warehouse is not reachable (`DATABASE_URL`).

---

## 7. Troubleshooting

| Symptom | Fix |
|---|---|
| `port is already allocated` | change `POSTGRES_PORT`, `API_PORT`, `WEB_PORT` or `METABASE_PORT` in `.env` |
| Growth charts show "needs ≥ 2 snapshots" | expected on day 1; they fill in after the next daily run |
| Few repositories have issue metrics | add `GITHUB_TOKEN`; enrichment rotates through all repositories over the following days |
| ETL run shows `partial` | some calls failed or hit the rate limit; see the run log on the Data Management page |
| Rebuild the Metabase dashboard | `docker compose run --rm metabase-setup python /app/metabase/setup_metabase.py --force` |
| PowerShell blocks `start.ps1` | use `start.bat`, which passes `-ExecutionPolicy Bypass` |

Full design discussion: [docs/PROJECT_REPORT.md](docs/PROJECT_REPORT.md).
