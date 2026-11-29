"""Route tests for GET /api/repos/overview."""

import asyncio
import os
import uuid
from types import SimpleNamespace

os.environ.setdefault("GITHUB_CLIENT_ID", "test-client")
os.environ.setdefault("GITHUB_CLIENT_SECRET", "test-secret")

import httpx

from src.db.session import get_db
from src.main import app


async def _fake_db():
    yield None


def _run(coro):
    app.dependency_overrides[get_db] = _fake_db
    try:
        return asyncio.run(coro)
    finally:
        app.dependency_overrides.clear()


def test_overview_empty_when_no_repos(monkeypatch):
    async def empty_list(db):
        return []

    monkeypatch.setattr("src.api.routes.risk.list_repos", empty_list)

    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            return await client.get("/api/repos/overview")

    response = _run(request())
    assert response.status_code == 200
    assert response.json() == []


def test_overview_filters_by_ids_and_skips_unknown(monkeypatch):
    keep_id = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
    other_id = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")

    async def two_repos(db):
        return [
            SimpleNamespace(
                id=keep_id,
                url="https://github.com/acme/keep",
                last_synced_at=None,
            ),
            SimpleNamespace(
                id=other_id,
                url="https://github.com/acme/other",
                last_synced_at=None,
            ),
        ]

    async def fake_row(db, repo):
        from src.api.schemas.risk import RepoRiskOverview

        return RepoRiskOverview(
            id=repo.id,
            name="acme/keep" if repo.id == keep_id else "acme/other",
            url=repo.url,
            analyzed_at=None,
            file_count=10,
            high_risk_file_count=4,
            high_risk_share=0.4,
            single_owner_high_risk_count=2,
            high_risk_changed_recent_count=1,
            worst_file_path="src/hot.py",
            worst_file_score=0.91,
            trend_delta=0.05,
            trend_direction="rising",
        )

    monkeypatch.setattr("src.api.routes.risk.list_repos", two_repos)
    monkeypatch.setattr("src.api.routes.risk._repo_overview_row", fake_row)

    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            return await client.get(
                f"/api/repos/overview?ids={keep_id},00000000-0000-0000-0000-000000000000"
            )

    response = _run(request())
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["id"] == str(keep_id)
    assert body[0]["highRiskShare"] == 0.4
    assert body[0]["trendDirection"] == "rising"


def test_overview_rejects_invalid_id():
    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            return await client.get("/api/repos/overview?ids=not-a-uuid")

    response = _run(request())
    assert response.status_code == 422
