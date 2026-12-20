"""Extract step: GitHub Search / Repos / Issues APIs and the GitHub Trending page."""
from __future__ import annotations

import logging
import re
import statistics
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

import requests
from bs4 import BeautifulSoup

from .config import Settings
from .github_client import GitHubClient, GitHubError, RateLimitExhausted

log = logging.getLogger("gh_etl.extract")


# ----------------------------------------------------------------------
# Repository discovery (Search API, paginated)
# ----------------------------------------------------------------------
def search_repositories(client: GitHubClient, settings: Settings) -> list[tuple[str, dict]]:
    """Return (source_query, repo_payload) pairs for all discovery queries."""
    results: list[tuple[str, dict]] = []
    queries = [f"{q} stars:>={settings.min_stars}" for q in settings.search_queries]
    since = (date.today() - timedelta(days=settings.emerging_window_days)).isoformat()
    # Emerging repositories: recently created, smaller star threshold.
    queries += [
        f"topic:llm created:>={since} stars:>={settings.emerging_min_stars}",
        f"topic:ai-agents created:>={since} stars:>={settings.emerging_min_stars}",
        f"topic:rag created:>={since} stars:>={settings.emerging_min_stars}",
    ]
    for q in queries:
        for page in range(1, settings.max_pages_per_query + 1):
            try:
                data = client.search("repositories", q, sort="stars", order="desc", per_page=100, page=page)
            except RateLimitExhausted as exc:
                log.warning("search quota exhausted during discovery: %s", exc)
                return results
            except GitHubError as exc:
                log.warning("search failed for %r page %d: %s", q, page, exc)
                break
            items = data.get("items", [])
            results.extend((q, it) for it in items)
            log.info("search %r page %d -> %d items (total_count=%s)", q, page, len(items), data.get("total_count"))
            if len(items) < 100 or page * 100 >= data.get("total_count", 0):
                break
    return results


def refresh_known_repositories(
    client: GitHubClient, full_names: list[str], batch_size: int = 20
) -> list[tuple[str, dict]]:
    """Re-observe previously tracked repositories that today's discovery did not
    return, so their time series stays continuous. Uses OR-ed ``repo:`` search
    qualifiers (one search call per batch) instead of one core call per repo."""
    out: list[tuple[str, dict]] = []

    def run(batch: list[str]) -> None:
        q = " ".join(f"repo:{n}" for n in batch)
        try:
            data = client.search("repositories", q, per_page=100)
        except GitHubError as exc:
            # 422 = one of the repos was renamed/deleted: split to isolate it
            if exc.status == 422 and len(batch) > 1:
                mid = len(batch) // 2
                run(batch[:mid])
                run(batch[mid:])
            else:
                log.info("refresh of %s skipped (%s)", batch, exc.status)
            return
        out.extend(("refresh:known", it) for it in data.get("items", []))

    for i in range(0, len(full_names), batch_size):
        try:
            run(full_names[i : i + batch_size])
        except RateLimitExhausted as exc:
            log.warning("search quota exhausted while refreshing known repos: %s", exc)
            break
    return out


def fetch_repository(client: GitHubClient, full_name: str) -> dict | None:
    try:
        return client.get(f"/repos/{full_name}")
    except GitHubError as exc:
        if exc.status in (404, 451):
            log.info("repository %s not available (%s)", full_name, exc.status)
            return None
        raise


# ----------------------------------------------------------------------
# Community metrics: issues vs pull requests (Search Issues API)
# ----------------------------------------------------------------------
@dataclass
class CommunityMetrics:
    watchers: int | None = None
    closed_issues: int | None = None
    open_prs: int | None = None
    merged_prs: int | None = None
    prs_opened_30d: int | None = None
    avg_resolution_hours: float | None = None
    median_resolution_hours: float | None = None
    resolution_sample_size: int | None = None
    complete: bool = False


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def collect_community_metrics(
    client: GitHubClient, full_name: str, sample_size: int = 100
) -> CommunityMetrics:
    """Collect issue and PR metrics for one repository.

    * ``is:issue`` / ``is:pr`` qualifiers keep issues and pull requests apart
      (GitHub's ``open_issues_count`` mixes both).
    * Resolution time = closed_at - created_at over the most recently updated
      closed issues whose state_reason is 'completed' (not 'not_planned').
    """
    m = CommunityMetrics()
    repo = f"repo:{full_name}"
    since30 = (date.today() - timedelta(days=30)).isoformat()

    closed = client.search(
        "issues", f"{repo} is:issue is:closed", sort="updated", order="desc", per_page=min(sample_size, 100)
    )
    m.closed_issues = int(closed.get("total_count", 0))
    durations: list[float] = []
    for it in closed.get("items", []):
        if it.get("pull_request"):
            continue
        if it.get("state_reason") not in (None, "completed"):
            continue
        c, z = _parse_ts(it.get("created_at")), _parse_ts(it.get("closed_at"))
        if c and z and z >= c:
            durations.append((z - c).total_seconds() / 3600.0)
    if durations:
        m.avg_resolution_hours = round(sum(durations) / len(durations), 2)
        m.median_resolution_hours = round(statistics.median(durations), 2)
    m.resolution_sample_size = len(durations)

    m.open_prs = int(client.search("issues", f"{repo} is:pr is:open", per_page=1).get("total_count", 0))
    m.merged_prs = int(client.search("issues", f"{repo} is:pr is:merged", per_page=1).get("total_count", 0))
    m.prs_opened_30d = int(
        client.search("issues", f"{repo} is:pr created:>={since30}", per_page=1).get("total_count", 0)
    )
    m.complete = True
    return m


# ----------------------------------------------------------------------
# GitHub Trending (HTML scraping)
# ----------------------------------------------------------------------
TRENDING_URL = "https://github.com/trending"
_NUM = re.compile(r"[\d,]+")


def _to_int(text: str | None) -> int | None:
    if not text:
        return None
    m = _NUM.search(text)
    return int(m.group(0).replace(",", "")) if m else None


def parse_trending_html(html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    rows: list[dict[str, Any]] = []
    for rank, art in enumerate(soup.select("article.Box-row"), start=1):
        link = art.select_one("h2 a[href]")
        if not link:
            continue
        full_name = link["href"].strip("/")
        if full_name.count("/") != 1:
            continue
        desc = art.select_one("p")
        lang = art.select_one('[itemprop="programmingLanguage"]')
        stars = art.select_one(f'a[href="/{full_name}/stargazers"]')
        forks = art.select_one(f'a[href="/{full_name}/forks"]')
        gained = None
        for span in art.select("span"):
            txt = span.get_text(" ", strip=True)
            if "stars today" in txt or "star today" in txt:
                gained = _to_int(txt)
                break
        rows.append(
            {
                "rank": rank,
                "full_name": full_name,
                "description": desc.get_text(" ", strip=True) if desc else None,
                "language": lang.get_text(strip=True) if lang else None,
                "stars_total": _to_int(stars.get_text() if stars else None),
                "forks_total": _to_int(forks.get_text() if forks else None),
                "stars_gained": gained,
            }
        )
    return rows


def scrape_trending(scopes: Iterable[str], timeout: int = 30) -> dict[str, list[dict[str, Any]]]:
    """Scrape the daily GitHub Trending list for each scope ('all' or a language slug)."""
    out: dict[str, list[dict[str, Any]]] = {}
    headers = {"User-Agent": "Mozilla/5.0 (github-trends-warehouse academic ETL)"}
    for scope in scopes:
        url = TRENDING_URL if scope == "all" else f"{TRENDING_URL}/{scope}"
        for attempt in range(1, 4):
            try:
                resp = requests.get(url, params={"since": "daily"}, headers=headers, timeout=timeout)
                resp.raise_for_status()
                out[scope] = parse_trending_html(resp.text)
                log.info("trending %s -> %d rows", scope, len(out[scope]))
                break
            except requests.RequestException as exc:
                log.warning("trending scrape %s failed (attempt %d): %s", scope, attempt, exc)
                if attempt == 3:
                    out[scope] = []
    return out


AI_PATTERN = re.compile(
    r"\b(llms?|ai|a\.i\.|agents?|agentic|gpts?|chatgpt|rag|language models?|generative|genai|diffusion|"
    r"transformers?|inference|embeddings?|mcp|chatbots?|copilot|claude|openai|gemini|llama|mistral|qwen|"
    r"deepseek|machine learning|deep learning|neural|prompts?|fine-?tun\w*|multimodal|vlm|asr|tts|"
    r"text-to-\w+|speech|vision-language|reasoning|model context protocol)\b",
    re.IGNORECASE,
)


def is_ai_related(*texts: str | None) -> bool:
    return any(t and AI_PATTERN.search(t) for t in texts)
