# Metric definitions and analytical formulas

All measures are calculated from stored observations. *Snapshot* means one row of
`dw.fact_repo_snapshot` (one repository on one UTC day).

| Metric | Formula / definition | Source | Missing values |
|---|---|---|---|
| Stars, forks | `stargazers_count`, `forks_count` at collection time | Search / Repos API | never missing |
| Watchers | `subscribers_count` (people watching notifications). The Search API's `watchers_count` is a legacy alias of stars and is **not** used. | `GET /repos/{owner}/{repo}` | NULL when not enriched |
| Open issues + PRs | GitHub `open_issues_count`, which counts both | Search API | never missing |
| Open PRs | `total_count` of `repo:X is:pr is:open` | Search Issues API | NULL when not enriched |
| Open issues | `open_issues_and_prs − open_prs` (floored at 0) | derived | NULL when not enriched |
| Closed issues | `total_count` of `repo:X is:issue is:closed` | Search Issues API | NULL when not enriched |
| Merged PRs | `total_count` of `repo:X is:pr is:merged` | Search Issues API | NULL when not enriched |
| PRs opened (30d) | `total_count` of `repo:X is:pr created:>=today−30` | Search Issues API | NULL when not enriched |
| Issue resolution time | For up to 100 most recently updated closed issues with `state_reason = completed`: `closed_at − created_at` in hours. Mean and median are stored with the sample size. | Search Issues API | NULL when no sample |
| Issue close ratio | `closed_issues / (open_issues + closed_issues)` | derived | NULL when not enriched |
| Star delta | `stars(t) − stars(previous stored snapshot)` | derived at load | NULL on first observation |
| Daily star growth | `star_delta / days_since_prev` | derived at load | NULL on first observation |
| Stars gained (N days) | `stars(last snapshot in window) − stars(first snapshot in window)`, window = `[max snapshot − N, max snapshot]` | `mart.fn_repo_growth(N)` | NULL with < 2 snapshots in window |
| % growth (N days) | `100 × stars gained / stars(first snapshot in window)` | `mart.fn_repo_growth(N)` | as above |
| 7-day moving average | `AVG(x) OVER (ORDER BY date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)` | API / views | — |
| Momentum | average daily growth in the last 7 days − average in the 7 days before (LAG over weekly buckets); > +20 % accelerating, < −20 % decelerating | `04_olap_queries.sql` Q1 | needs ≥ 2 weeks |
| Trending rank | position on `github.com/trending[/language]?since=daily` at scrape time | Trending HTML | — |
| Daily stars gained (Trending) | the "N stars today" figure on the Trending page | Trending HTML | NULL if not shown |
| Post-trending multiplier | `avg daily growth after first trending day / avg daily growth before` | `mart.v_post_trending` | NULL without observations on both sides |
| Community Health Index (0–100) | `45 × close ratio + 35 × 1/(1 + median resolution days / 7) + 20 × min(PRs opened 30d / 50, 1)` | `mart.v_community_health` | only repos with metrics |
| Consistency (long-term growth) | share of observed days with positive growth, ranked with a low coefficient of variation (sd / mean) of daily growth; needs ≥ 7 observations | `04_olap_queries.sql` Q7 | — |
| AI category | first matching rule in priority order: AI Agents → RAG → AI Frameworks & Tooling → Generative AI → LLM (topics first, then description keywords), else "Other AI" | `transform.classify_category` | — |
| Active organizations | distinct owners of type `Organization` with at least one tracked repository | `mart.v_repo_latest` | — |

## Coverage and sampling notes

* **Discovery**: GitHub Search returns at most 1,000 results per query. The ETL runs 15 topic queries
  (12 established topics with ≥ 1,000 stars, plus 3 "emerging" queries for repositories created in the
  last 120 days with ≥ 200 stars), with up to 2 pages of 100 each. Repositories tracked earlier but
  missing from today's results are re-observed through batched `repo:` searches, so their time series
  stays continuous.
* **Trending**: five daily lists (`all`, `python`, `typescript`, `jupyter-notebook`, `rust`). Only
  AI-related entries are stored (keyword filter on name and description, or already tracked). The
  stored rank is the original position on GitHub's list.
* **Community enrichment** needs 4 search calls + 1 core call per repository. It runs for a rotating
  subset each day (default 150 with a token, 25 without), prioritising repositories trending today and
  those checked least recently. Dashboards always use each repository's most recent collected values
  and show the observation date.
