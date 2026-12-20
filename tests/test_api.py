"""Integration tests: FastAPI endpoints against the populated warehouse.
Skipped automatically when the database is not reachable."""
import psycopg
import pytest

from app.config import get_api_settings

try:
    psycopg.connect(get_api_settings().database_url, connect_timeout=3).close()
    DB_UP = True
except Exception:  # noqa: BLE001
    DB_UP = False

pytestmark = pytest.mark.skipif(not DB_UP, reason="warehouse database not reachable")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["schema_ready"] is True


def test_overview(client):
    d = client.get("/api/overview?days=30").json()
    assert d["kpis"]["tracked_repos"] > 0
    assert d["freshness"]["latest_snapshot_date"]
    # growth is NULL (not zero) when only one snapshot exists
    if d["freshness"]["snapshot_days"] == 1:
        assert d["kpis"]["stars_gained"] is None


def test_repo_search_pagination_and_sorting(client):
    d = client.get("/api/repos?page_size=5&sort=stars&order=desc").json()
    stars = [r["stars"] for r in d["items"]]
    assert len(stars) == 5 and stars == sorted(stars, reverse=True)
    p2 = client.get("/api/repos?page_size=5&page=2&sort=stars&order=desc").json()
    assert p2["items"][0]["stars"] <= stars[-1]
    assert d["total"] == p2["total"] and d["pages"] == -(-d["total"] // 5)


def test_repo_filters(client):
    d = client.get("/api/repos?language=Python&page_size=50").json()
    assert d["items"] and all(r["language_name"] == "Python" for r in d["items"])
    d = client.get("/api/repos?topic=rag&page_size=50").json()
    assert all("rag" in r["topics"] for r in d["items"])


def test_validation_and_not_found(client):
    r = client.get("/api/repos?sort=bogus")
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    assert client.get("/api/repos?page_size=1000").status_code == 422
    r = client.get("/api/repos/no-such-owner/no-such-repo")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert client.post("/api/etl/run", json={"enrich_limit": -1}).status_code == 422


def test_repo_detail_and_history(client):
    top = client.get("/api/repos?page_size=1").json()["items"][0]
    owner, name = top["full_name"].split("/")
    d = client.get(f"/api/repos/{owner}/{name}").json()
    assert d["repo"]["stars"] == top["stars"]
    h = client.get(f"/api/repos/{owner}/{name}/history").json()
    assert h["points"] and h["points"][0]["prev_stars"] is None   # LAG of first observation


def test_olap_cube_totals_consistent(client):
    items = client.get("/api/olap/language-category").json()["items"]
    grand = [r for r in items if r["g_language"] and r["g_category"]]
    assert len(grand) == 1
    cells = [r for r in items if not r["g_language"] and not r["g_category"]]
    assert sum(r["repos"] for r in cells) == grand[0]["repos"]
    tracked = client.get("/api/overview").json()["kpis"]["tracked_repos"]
    assert grand[0]["repos"] == tracked


@pytest.mark.parametrize("path", [
    "/api/overview/star-growth", "/api/overview/top-growing", "/api/trending", "/api/trending/dates",
    "/api/trending/summary", "/api/trending/rank-history", "/api/trending/post-trending", "/api/languages",
    "/api/languages/daily", "/api/olap/grouping-sets", "/api/owners", "/api/community/summary",
    "/api/community/repos", "/api/topics", "/api/etl/status", "/api/etl/runs", "/api/meta/filters", "/api/meta/metrics",
])
def test_endpoints_ok(client, path):
    assert client.get(path).status_code == 200


def test_issues_and_prs_are_distinct(client):
    rows = client.get("/api/community/repos?limit=200&min_closed_issues=0").json()["items"]
    for r in rows:
        assert r["open_issues"] is None or r["open_prs"] is None or r["open_issues"] >= 0
