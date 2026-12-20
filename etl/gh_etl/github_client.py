"""GitHub REST API client with authentication, throttling, rate-limit
handling, retries with exponential backoff, and call accounting."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

import requests

from .config import Settings

log = logging.getLogger("gh_etl.github")

API = "https://api.github.com"


class RateLimitExhausted(RuntimeError):
    """Raised when the remaining quota for a resource is 0 and the reset is
    further away than the configured maximum wait."""

    def __init__(self, resource: str, reset_in: float):
        super().__init__(f"GitHub '{resource}' rate limit exhausted; resets in {reset_in:.0f}s")
        self.resource = resource
        self.reset_in = reset_in


class GitHubError(RuntimeError):
    def __init__(self, status: int, message: str, url: str):
        super().__init__(f"GitHub API {status} for {url}: {message}")
        self.status = status


@dataclass
class _Quota:
    remaining: int | None = None
    limit: int | None = None
    reset_epoch: float | None = None
    last_call: float = 0.0


@dataclass
class GitHubClient:
    settings: Settings
    session: requests.Session = field(default_factory=requests.Session)
    calls: int = 0
    quotas: dict[str, _Quota] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.session.headers.update(
            {
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "github-trends-warehouse-etl",
            }
        )
        if self.settings.github_token:
            self.session.headers["Authorization"] = f"Bearer {self.settings.github_token}"

    # ------------------------------------------------------------------
    @property
    def search_interval(self) -> float:
        # search: 30 req/min authenticated, 10 req/min anonymous
        return 2.1 if self.settings.authenticated else 6.2

    def _quota(self, resource: str) -> _Quota:
        return self.quotas.setdefault(resource, _Quota())

    def _wait_for(self, resource: str) -> None:
        q = self._quota(resource)
        if resource == "search":
            gap = time.monotonic() - q.last_call
            if gap < self.search_interval:
                time.sleep(self.search_interval - gap)
        if q.remaining is not None and q.remaining <= 0 and q.reset_epoch:
            wait = q.reset_epoch - time.time() + 1
            if wait > self.settings.max_rate_wait_seconds:
                raise RateLimitExhausted(resource, wait)
            if wait > 0:
                log.info("rate limit reached for %s; sleeping %.0fs", resource, wait)
                time.sleep(wait)
            q.remaining = None

    def _record(self, resource: str, resp: requests.Response) -> None:
        q = self._quota(resource)
        q.last_call = time.monotonic()
        h = resp.headers
        if "X-RateLimit-Remaining" in h:
            q.remaining = int(h["X-RateLimit-Remaining"])
            q.limit = int(h.get("X-RateLimit-Limit", 0) or 0)
            q.reset_epoch = float(h.get("X-RateLimit-Reset", 0) or 0)

    def remaining(self, resource: str = "core") -> int | None:
        return self._quota(resource).remaining

    def can_spend(self, resource: str, n: int = 1) -> bool:
        q = self._quota(resource)
        if q.remaining is None:
            return True
        if q.remaining >= n:
            return True
        return bool(q.reset_epoch and q.reset_epoch - time.time() < self.settings.max_rate_wait_seconds)

    # ------------------------------------------------------------------
    def get(self, path: str, params: dict[str, Any] | None = None, resource: str = "core") -> Any:
        url = path if path.startswith("http") else f"{API}{path}"
        attempt = 0
        while True:
            attempt += 1
            self._wait_for(resource)
            try:
                resp = self.session.get(url, params=params, timeout=self.settings.request_timeout)
            except requests.RequestException as exc:
                if attempt > self.settings.max_retries:
                    raise
                backoff = min(2**attempt, 60)
                log.warning("network error %s (attempt %d); retrying in %ss", exc, attempt, backoff)
                time.sleep(backoff)
                continue
            self.calls += 1
            self._record(resource, resp)

            if resp.status_code == 200:
                return resp.json()

            # primary / secondary rate limit
            if resp.status_code in (403, 429):
                retry_after = resp.headers.get("Retry-After")
                remaining = resp.headers.get("X-RateLimit-Remaining")
                if retry_after or remaining == "0" or "rate limit" in resp.text.lower():
                    if retry_after:
                        wait = float(retry_after)
                    else:
                        reset = float(resp.headers.get("X-RateLimit-Reset", time.time() + 60))
                        wait = max(reset - time.time() + 1, 1)
                    if wait > self.settings.max_rate_wait_seconds or attempt > self.settings.max_retries:
                        raise RateLimitExhausted(resource, wait)
                    log.warning("rate limited on %s; waiting %.0fs (attempt %d)", resource, wait, attempt)
                    time.sleep(wait)
                    continue
            if resp.status_code >= 500 and attempt <= self.settings.max_retries:
                backoff = min(2**attempt, 60)
                log.warning("server error %s on %s; retrying in %ss", resp.status_code, url, backoff)
                time.sleep(backoff)
                continue
            try:
                message = resp.json().get("message", resp.text[:200])
            except ValueError:
                message = resp.text[:200]
            raise GitHubError(resp.status_code, message, url)

    def search(self, kind: str, q: str, **params: Any) -> dict[str, Any]:
        return self.get(f"/search/{kind}", params={"q": q, **params}, resource="search")

    def refresh_rate_limits(self) -> dict[str, Any]:
        """/rate_limit does not count against the quota."""
        data = self.session.get(f"{API}/rate_limit", timeout=self.settings.request_timeout).json()
        for name, res in data.get("resources", {}).items():
            q = self._quota(name)
            q.remaining, q.limit, q.reset_epoch = res["remaining"], res["limit"], float(res["reset"])
        return data
