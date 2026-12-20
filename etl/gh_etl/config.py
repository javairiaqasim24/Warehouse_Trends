"""Environment-based configuration for the ETL pipeline."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional: load a local .env when running outside Docker
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
except Exception:  # pragma: no cover
    pass


def _int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def _list(name: str, default: str) -> list[str]:
    return [p.strip() for p in os.getenv(name, default).split(",") if p.strip()]


# Discovery queries for the GitHub Search API. Each is combined with a
# star threshold and paginated. Categories are assigned later from topics
# and descriptions (transform.classify_category), not from the query.
DEFAULT_SEARCH_QUERIES = [
    "topic:llm",
    "topic:large-language-models",
    "topic:rag",
    "topic:retrieval-augmented-generation",
    "topic:ai-agents",
    "topic:ai-agent",
    "topic:generative-ai",
    "topic:genai",
    "topic:llmops",
    "topic:llm-inference",
    "topic:mcp",
    "topic:llm-framework",
]


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", "postgresql://dwbi:dwbi_password@localhost:5432/github_dw"
        )
    )
    github_token: str = field(default_factory=lambda: os.getenv("GITHUB_TOKEN", "").strip())
    search_queries: list[str] = field(
        default_factory=lambda: _list("ETL_SEARCH_QUERIES", ",".join(DEFAULT_SEARCH_QUERIES))
    )
    min_stars: int = field(default_factory=lambda: _int("ETL_MIN_STARS", 1000))
    max_pages_per_query: int = field(default_factory=lambda: _int("ETL_MAX_PAGES", 2))
    emerging_window_days: int = field(default_factory=lambda: _int("ETL_EMERGING_DAYS", 120))
    emerging_min_stars: int = field(default_factory=lambda: _int("ETL_EMERGING_MIN_STARS", 200))
    # How many repositories get issue / PR / watcher metrics per run (rotating).
    enrich_limit_auth: int = field(default_factory=lambda: _int("ETL_ENRICH_LIMIT", 150))
    enrich_limit_anon: int = field(default_factory=lambda: _int("ETL_ENRICH_LIMIT_ANON", 25))
    resolution_sample: int = field(default_factory=lambda: _int("ETL_RESOLUTION_SAMPLE", 100))
    trending_scopes: list[str] = field(
        default_factory=lambda: _list("ETL_TRENDING_SCOPES", "all,python,typescript,jupyter-notebook,rust")
    )
    request_timeout: int = field(default_factory=lambda: _int("ETL_HTTP_TIMEOUT", 30))
    max_retries: int = field(default_factory=lambda: _int("ETL_MAX_RETRIES", 4))
    max_rate_wait_seconds: int = field(default_factory=lambda: _int("ETL_MAX_RATE_WAIT", 90))
    schedule_hour: int = field(default_factory=lambda: _int("ETL_SCHEDULE_HOUR", 2))
    schedule_minute: int = field(default_factory=lambda: _int("ETL_SCHEDULE_MINUTE", 0))
    run_on_startup: bool = field(
        default_factory=lambda: os.getenv("ETL_RUN_ON_STARTUP", "true").lower() in ("1", "true", "yes")
    )
    sql_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv("DB_SQL_DIR", str(Path(__file__).resolve().parents[2] / "database"))
        )
    )
    log_dir: Path = field(
        default_factory=lambda: Path(os.getenv("LOG_DIR", str(Path(__file__).resolve().parents[2] / "logs")))
    )
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").upper())

    @property
    def authenticated(self) -> bool:
        return bool(self.github_token)

    @property
    def enrich_limit(self) -> int:
        return self.enrich_limit_auth if self.authenticated else self.enrich_limit_anon


def get_settings() -> Settings:
    return Settings()
