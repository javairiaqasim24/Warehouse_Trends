"""Filter values and metric definitions."""
from __future__ import annotations

from fastapi import APIRouter

from ..db import fetch_all

router = APIRouter(prefix="/api/meta", tags=["meta"])

METRICS = [
    {"metric": "Stars / Forks", "definition": "stargazers_count / forks_count reported by the GitHub REST API at collection time.",
     "source": "GitHub Search & Repos API"},
    {"metric": "Watchers", "definition": "subscribers_count from GET /repos/{owner}/{repo}. The search API's watchers_count "
     "duplicates stars, so it is not used. NULL = not collected for that snapshot.", "source": "GitHub Repos API"},
    {"metric": "Star delta", "definition": "stars(today) − stars(previous stored snapshot). NULL when no earlier snapshot exists.",
     "source": "Derived (Fact_Repo_Snapshot)"},
    {"metric": "Daily star growth", "definition": "star_delta ÷ days between the two snapshots.", "source": "Derived"},
    {"metric": "Stars gained (window)", "definition": "stars at last snapshot − stars at first snapshot inside "
     "[latest snapshot − N days, latest snapshot]. Requires ≥ 2 snapshots.", "source": "mart.fn_repo_growth"},
    {"metric": "% growth (window)", "definition": "100 × stars gained ÷ stars at the first snapshot of the window.",
     "source": "mart.fn_repo_growth"},
    {"metric": "Open issues", "definition": "open_issues_count − open pull requests (GitHub counts PRs as issues).",
     "source": "Repos API + Search Issues API (is:pr is:open)"},
    {"metric": "Closed issues", "definition": "total_count of `repo:X is:issue is:closed` (pull requests excluded).",
     "source": "Search Issues API"},
    {"metric": "Merged PRs / PRs opened 30d", "definition": "`is:pr is:merged` and `is:pr created:>=today−30d` counts.",
     "source": "Search Issues API"},
    {"metric": "Issue resolution time", "definition": "closed_at − created_at for up to 100 most recently updated closed "
     "issues with state_reason = completed; mean and median, in hours.", "source": "Search Issues API"},
    {"metric": "Issue close ratio", "definition": "closed issues ÷ (open issues + closed issues).", "source": "Derived"},
    {"metric": "Community Health Index", "definition": "45 × close ratio + 35 × 1/(1 + median resolution days / 7) "
     "+ 20 × min(PRs opened in 30d / 50, 1). Range 0–100.", "source": "mart.v_community_health"},
    {"metric": "Trending rank / stars today", "definition": "Position and 'N stars today' on github.com/trending "
     "(since=daily) at scrape time. Only AI-related entries are stored.", "source": "GitHub Trending (HTML)"},
    {"metric": "Post-trending growth multiplier", "definition": "avg daily star growth after the first trending day ÷ "
     "avg daily star growth before it, using real snapshots only.", "source": "mart.v_post_trending"},
    {"metric": "AI category", "definition": "Rule-based: first match of topic keywords in priority order Agents → RAG → "
     "Frameworks & Tooling → Generative AI → LLM, falling back to description keywords.", "source": "ETL transform"},
]


@router.get("/filters")
def filters() -> dict:
    return {
        "languages": [r["language_name"] for r in fetch_all(
            "SELECT language_name FROM mart.v_repo_latest GROUP BY 1 ORDER BY count(*) DESC")],
        "categories": [r["ai_category"] for r in fetch_all(
            "SELECT ai_category FROM mart.v_repo_latest GROUP BY 1 ORDER BY count(*) DESC")],
        "topics": [r["topic_name"] for r in fetch_all(
            """SELECT t.topic_name FROM dw.dim_topic t JOIN dw.bridge_repo_topic b USING (topic_key)
               GROUP BY 1 ORDER BY count(*) DESC LIMIT 150""")],
        "owners": [r["owner_login"] for r in fetch_all(
            "SELECT owner_login FROM mart.v_repo_latest GROUP BY 1 ORDER BY sum(stars) DESC LIMIT 300")],
    }


@router.get("/metrics")
def metrics() -> dict:
    return {"metrics": METRICS}
