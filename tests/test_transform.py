"""Offline unit tests for extraction parsing and transformation rules."""
from pathlib import Path

from gh_etl.extract import is_ai_related, parse_trending_html
from gh_etl.transform import (
    classify_category,
    flatten_repo,
    is_ai_topic,
    language_family,
    standardize_language,
    transform_repositories,
)

FIXTURE = Path(__file__).parent / "fixtures" / "trending_sample.html"


def payload(**kw):
    base = {
        "id": 1, "full_name": "acme/agent-kit", "name": "agent-kit",
        "owner": {"id": 10, "login": "acme", "type": "Organization", "avatar_url": "a", "html_url": "h"},
        "description": "  An   AI agent framework ", "html_url": "https://github.com/acme/agent-kit",
        "language": "python", "topics": ["AI-Agents", "llm", "llm"], "license": {"spdx_id": "MIT", "name": "MIT"},
        "stargazers_count": 100, "forks_count": 5, "open_issues_count": 7, "size": 10,
        "created_at": "2024-01-02T03:04:05Z", "pushed_at": "2026-12-01T00:00:00Z",
        "updated_at": "2026-12-02T00:00:00Z",
    }
    base.update(kw)
    return base


def test_language_standardization():
    assert standardize_language(None) == "Unknown"
    assert standardize_language("  ") == "Unknown"
    assert standardize_language("python") == "Python"
    assert standardize_language("jupyter notebook") == "Jupyter Notebook"
    assert standardize_language("Zig") == "Zig"
    assert language_family("TypeScript") == "Web (JS/TS)"
    assert language_family("Brainfuck") == "Other"


def test_category_priority_and_fallback():
    assert classify_category(["llm", "rag"], "x", None) == "RAG"
    assert classify_category(["llm", "ai-agents", "rag"], "x", None) == "AI Agents"
    assert classify_category(["llm"], "x", None) == "LLM"
    assert classify_category([], "x", "A retrieval augmented generation engine") == "RAG"
    assert classify_category([], "x", "photo editor") == "Other AI"


def test_ai_topic_detection():
    assert is_ai_topic("llm-inference")
    assert is_ai_topic("langchain")
    assert not is_ai_topic("javascript")


def test_transform_cleans_dedupes_and_validates():
    recs = [
        flatten_repo(payload(), "topic:llm"),
        flatten_repo(payload(stargazers_count=120, updated_at="2026-12-03T00:00:00Z"), "topic:ai-agents"),
        flatten_repo(payload(id=2, full_name="bad name"), "topic:llm"),
        flatten_repo(payload(id=3, full_name="x/y", created_at=None), "topic:llm"),
        flatten_repo(payload(id=4, full_name="x/z", stargazers_count=-1), "topic:llm"),
        flatten_repo(payload(id=5, full_name="x/w", language=None, license=None, description=None), "topic:llm"),
    ]
    df, report = transform_repositories(recs)
    assert report["duplicates_removed"] == 1
    assert report["dropped_bad_full_name"] == 1
    assert report["dropped_missing_required"] == 1
    assert report["dropped_negative_counts"] == 1
    assert len(df) == 2
    row = df[df.repo_id == 1].iloc[0]
    assert row.stars == 120                              # freshest observation kept
    assert row.source_queries == ["topic:ai-agents", "topic:llm"]
    assert row.topics == ["ai-agents", "llm"]            # lower-cased, de-duplicated
    assert row.description == "An AI agent framework"    # whitespace normalized
    assert row.language == "Python"
    assert str(row.created_at.tz) == "UTC"
    assert row.ai_category == "AI Agents"
    other = df[df.repo_id == 5].iloc[0]
    assert other.language == "Unknown" and other.license_spdx is None


def test_search_watchers_not_mistaken_for_stars():
    rec = flatten_repo(payload(watchers_count=100), "q")
    assert rec["watchers"] is None  # only subscribers_count is a real watcher count


def test_parse_trending_fixture():
    rows = parse_trending_html(FIXTURE.read_text(encoding="utf-8"))
    assert [r["rank"] for r in rows] == [1, 2, 3]
    first = rows[0]
    assert first["full_name"].count("/") == 1
    assert isinstance(first["stars_gained"], int) and first["stars_gained"] > 0
    assert isinstance(first["stars_total"], int) and first["stars_total"] >= first["stars_gained"]


def test_ai_relevance_filter():
    assert is_ai_related("A local LLM inference server", None)
    assert is_ai_related(None, "acme/rag-toolkit")
    assert not is_ai_related("A photo gallery app", "immich-app/immich")
