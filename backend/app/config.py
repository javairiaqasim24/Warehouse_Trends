"""API configuration (environment-based)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
except Exception:  # pragma: no cover
    pass


class ApiSettings:
    def __init__(self) -> None:
        self.database_url = os.getenv(
            "DATABASE_URL", "postgresql://dwbi:dwbi_password@localhost:5433/github_dw"
        )
        self.pool_min = int(os.getenv("DB_POOL_MIN", "1"))
        self.pool_max = int(os.getenv("DB_POOL_MAX", "10"))
        self.cors_origins = [
            o.strip()
            for o in os.getenv("CORS_ORIGINS", "http://localhost:8080,http://localhost:5173").split(",")
            if o.strip()
        ]
        self.statement_timeout_ms = int(os.getenv("DB_STATEMENT_TIMEOUT_MS", "15000"))
        self.github_authenticated = bool(os.getenv("GITHUB_TOKEN", "").strip())


@lru_cache
def get_api_settings() -> ApiSettings:
    return ApiSettings()
