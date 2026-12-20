"""Transform step: cleaning, validation, standardization, deduplication and
derived attributes, implemented with pandas."""
from __future__ import annotations

import logging
import re
from typing import Any

import pandas as pd

log = logging.getLogger("gh_etl.transform")

# ----------------------------------------------------------------------
# Language standardization
# ----------------------------------------------------------------------
LANGUAGE_ALIASES = {
    "jupyter notebook": "Jupyter Notebook",
    "ipython notebook": "Jupyter Notebook",
    "c++": "C++",
    "cpp": "C++",
    "c#": "C#",
    "csharp": "C#",
    "golang": "Go",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "python": "Python",
    "py": "Python",
    "rust": "Rust",
    "go": "Go",
    "java": "Java",
    "kotlin": "Kotlin",
    "swift": "Swift",
    "shell": "Shell",
    "html": "HTML",
    "css": "CSS",
    "mdx": "MDX",
    "cuda": "Cuda",
    "vue": "Vue",
}

LANGUAGE_FAMILY = {
    "Python": "Python",
    "Jupyter Notebook": "Python",
    "TypeScript": "Web (JS/TS)",
    "JavaScript": "Web (JS/TS)",
    "Vue": "Web (JS/TS)",
    "Svelte": "Web (JS/TS)",
    "HTML": "Web (JS/TS)",
    "CSS": "Web (JS/TS)",
    "MDX": "Web (JS/TS)",
    "C++": "Systems",
    "C": "Systems",
    "Rust": "Systems",
    "Go": "Systems",
    "Cuda": "Systems",
    "Zig": "Systems",
    "Java": "JVM",
    "Kotlin": "JVM",
    "Scala": "JVM",
    "C#": ".NET",
    "Swift": "Mobile",
    "Dart": "Mobile",
    "Shell": "Scripting",
    "PowerShell": "Scripting",
    "Unknown": "Unknown",
}


def standardize_language(value: Any) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "Unknown"
    text = str(value).strip()
    if not text:
        return "Unknown"
    return LANGUAGE_ALIASES.get(text.lower(), text)


def language_family(name: str) -> str:
    return LANGUAGE_FAMILY.get(name, "Other")


# ----------------------------------------------------------------------
# AI category classification (rule-based, priority ordered)
# ----------------------------------------------------------------------
CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("AI Agents", ["agent", "agents", "ai-agent", "ai-agents", "multi-agent", "agentic", "mcp",
                   "model-context-protocol", "autonomous-agents", "computer-use", "browser-use"]),
    ("RAG", ["rag", "retrieval-augmented-generation", "retrieval", "vector-database", "vector-search",
             "embeddings", "knowledge-graph", "graphrag", "semantic-search"]),
    ("AI Frameworks & Tooling", ["llmops", "llm-inference", "inference", "llm-serving", "serving", "fine-tuning",
                                 "finetuning", "quantization", "llm-framework", "sdk", "evaluation", "llm-eval",
                                 "mlops", "observability", "gateway", "deployment", "cuda", "gpu", "training"]),
    ("Generative AI", ["generative-ai", "genai", "diffusion", "stable-diffusion", "text-to-image",
                       "image-generation", "text-to-speech", "tts", "video-generation", "comfyui", "aigc"]),
    ("LLM", ["llm", "llms", "large-language-models", "large-language-model", "gpt", "chatgpt",
             "language-model", "chatbot", "openai", "llama", "transformers", "nlp"]),
]

AI_TOPIC_TOKENS = {
    "ai", "llm", "llms", "gpt", "rag", "agent", "agents", "agentic", "genai", "generative", "diffusion",
    "openai", "chatgpt", "claude", "anthropic", "gemini", "llama", "mistral", "qwen", "deepseek",
    "langchain", "llamaindex", "transformers", "embeddings", "mcp", "nlp", "machine", "deep",
    "neural", "inference", "multimodal", "chatbot", "prompt", "copilot", "vector", "retrieval",
    "huggingface", "ollama", "vllm", "tts", "asr", "speech", "vision", "ml", "mlops", "llmops",
}


def is_ai_topic(topic: str) -> bool:
    return any(tok in AI_TOPIC_TOKENS for tok in re.split(r"[-_]", topic.lower()))


def classify_category(topics: list[str], name: str, description: str | None) -> str:
    topic_set = {t.lower() for t in topics}
    text = f"{name} {description or ''}".lower()
    for category, keys in CATEGORY_RULES:
        if topic_set.intersection(keys):
            return category
    # fall back to description keywords using the same priority order
    for category, keys in CATEGORY_RULES:
        if any(re.search(rf"\b{re.escape(k.replace('-', ' '))}\b", text) for k in keys if len(k) > 3):
            return category
    return "Other AI"


# ----------------------------------------------------------------------
# Repository records
# ----------------------------------------------------------------------
REPO_COLUMNS = [
    "repo_id", "full_name", "name", "owner_id", "owner_login", "owner_type", "owner_avatar_url",
    "owner_html_url", "description", "html_url", "homepage", "language", "language_family",
    "topics", "license_spdx", "license_name", "stars", "forks", "watchers", "open_issues_and_prs",
    "size_kb", "is_fork", "is_archived", "default_branch", "created_at", "pushed_at", "gh_updated_at",
    "ai_category", "discovered_via", "source_queries",
]


def _clean_text(value: Any, max_len: int = 2000) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text[:max_len] if text else None


def flatten_repo(payload: dict, source_query: str, discovered_via: str = "search") -> dict[str, Any]:
    owner = payload.get("owner") or {}
    lic = payload.get("license") or {}
    spdx = lic.get("spdx_id")
    return {
        "repo_id": payload.get("id"),
        "full_name": payload.get("full_name"),
        "name": payload.get("name"),
        "owner_id": owner.get("id"),
        "owner_login": owner.get("login"),
        "owner_type": owner.get("type"),
        "owner_avatar_url": owner.get("avatar_url"),
        "owner_html_url": owner.get("html_url"),
        "description": payload.get("description"),
        "html_url": payload.get("html_url"),
        "homepage": payload.get("homepage"),
        "language": payload.get("language"),
        "topics": payload.get("topics") or [],
        "license_spdx": None if spdx in (None, "NOASSERTION") else spdx,
        "license_name": lic.get("name"),
        "stars": payload.get("stargazers_count"),
        "forks": payload.get("forks_count"),
        # Search results report watchers_count == stargazers_count; the real
        # watcher (subscriber) count only comes from GET /repos/{owner}/{repo}.
        "watchers": payload.get("subscribers_count"),
        "open_issues_and_prs": payload.get("open_issues_count"),
        "size_kb": payload.get("size"),
        "is_fork": bool(payload.get("fork")),
        "is_archived": bool(payload.get("archived")),
        "default_branch": payload.get("default_branch"),
        "created_at": payload.get("created_at"),
        "pushed_at": payload.get("pushed_at"),
        "gh_updated_at": payload.get("updated_at"),
        "discovered_via": discovered_via,
        "source_query": source_query,
    }


class ValidationReport(dict):
    """Counts of rows dropped / repaired per rule (fed to data-quality checks)."""


def transform_repositories(records: list[dict[str, Any]]) -> tuple[pd.DataFrame, ValidationReport]:
    report = ValidationReport(input_rows=len(records))
    if not records:
        return pd.DataFrame(columns=REPO_COLUMNS), report
    df = pd.DataFrame.from_records(records)

    # --- validation: required keys
    required = ["repo_id", "full_name", "owner_id", "owner_login", "html_url", "created_at", "stars"]
    missing = df[required].isna().any(axis=1)
    report["dropped_missing_required"] = int(missing.sum())
    df = df[~missing].copy()
    bad_name = ~df["full_name"].astype(str).str.fullmatch(r"[\w.\-]+/[\w.\-]+")
    report["dropped_bad_full_name"] = int(bad_name.sum())
    df = df[~bad_name]

    # --- numeric cleaning
    for col in ["repo_id", "owner_id", "stars", "forks", "open_issues_and_prs", "size_kb"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["watchers"] = pd.to_numeric(df["watchers"], errors="coerce")
    neg = (df["stars"] < 0) | (df["forks"] < 0)
    report["dropped_negative_counts"] = int(neg.sum())
    df = df[~neg]
    report["filled_missing_forks"] = int(df["forks"].isna().sum())
    df["forks"] = df["forks"].fillna(0)
    df["open_issues_and_prs"] = df["open_issues_and_prs"].fillna(0)

    # --- timestamps → timezone-aware UTC
    for col in ["created_at", "pushed_at", "gh_updated_at"]:
        df[col] = pd.to_datetime(df[col], utc=True, errors="coerce")
    bad_created = df["created_at"].isna()
    report["dropped_bad_created_at"] = int(bad_created.sum())
    df = df[~bad_created]

    # --- text & categorical standardization
    df["description"] = df["description"].map(_clean_text)
    df["homepage"] = df["homepage"].map(lambda v: _clean_text(v, 500))
    df["language"] = df["language"].map(standardize_language)
    df["language_family"] = df["language"].map(language_family)
    df["owner_type"] = df["owner_type"].where(df["owner_type"].isin(["User", "Organization", "Bot"]), "Unknown")
    df["topics"] = df["topics"].map(
        lambda ts: sorted({str(t).strip().lower() for t in (ts or []) if str(t).strip()})
    )

    # --- deduplication: same repo returned by several queries. Keep the
    # freshest observation, union the source queries and topics.
    df = df.sort_values(["repo_id", "gh_updated_at", "stars"], ascending=[True, False, False])
    sources = df.groupby("repo_id")["source_query"].agg(lambda s: sorted(set(s)))
    watchers = df.groupby("repo_id")["watchers"].max()
    before = len(df)
    df = df.drop_duplicates(subset="repo_id", keep="first").set_index("repo_id")
    df["source_queries"] = sources
    df["watchers"] = watchers
    df = df.reset_index()
    report["duplicates_removed"] = before - len(df)

    df["ai_category"] = [
        classify_category(t, n, d) for t, n, d in zip(df["topics"], df["name"], df["description"])
    ]
    for col in ["repo_id", "owner_id", "stars", "forks", "open_issues_and_prs"]:
        df[col] = df[col].astype("int64")
    df["size_kb"] = df["size_kb"].astype("Int64")
    df["watchers"] = df["watchers"].astype("Int64")
    report["output_rows"] = len(df)
    log.info("transform: %s", dict(report))
    return df[REPO_COLUMNS], report


def transform_trending(scraped: dict[str, list[dict[str, Any]]]) -> pd.DataFrame:
    rows = [dict(r, scope=scope) for scope, rs in scraped.items() for r in rs]
    df = pd.DataFrame.from_records(
        rows, columns=["scope", "rank", "full_name", "description", "language", "stars_total",
                       "forks_total", "stars_gained"]
    )
    if df.empty:
        return df
    df["full_name"] = df["full_name"].str.strip()
    df["language"] = df["language"].map(standardize_language)
    df["description"] = df["description"].map(_clean_text)
    df = df.drop_duplicates(subset=["scope", "full_name"], keep="first")
    return df
