"""Tests for GET /api/repos/{repo_id}/report.pdf and the PDF renderer helpers.

The database lookup and the Chromium renderer are faked, so these run
without Postgres or a browser. One opt-in test renders a real PDF.
"""

import asyncio
import datetime
import os
import uuid
from types import SimpleNamespace

os.environ.setdefault("GITHUB_CLIENT_ID", "test-client")
os.environ.setdefault("GITHUB_CLIENT_SECRET", "test-secret")

import httpx
import pytest

from src.api.routes.risk import report_filename
from src.db.session import get_db
from src.main import app
from src.services.report import pdf as pdf_module
from src.services.report.pdf import PdfRenderFailed, PdfRendererUnavailable, report_page_url

REPO_ID = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
FAKE_PDF = b"%PDF-1.7\nfake\n%%EOF"


async def _fake_db():
    yield None


def _get(path: str) -> httpx.Response:
    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.get(path)

    app.dependency_overrides[get_db] = _fake_db
    try:
        return asyncio.run(request())
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def known_repo(monkeypatch):
    """get_repo finds REPO_ID (tartley/colorama) and nothing else."""

    async def fake_get_repo(db, repo_id):
        if repo_id == REPO_ID:
            return SimpleNamespace(id=REPO_ID, url="https://github.com/tartley/colorama")
        return None

    monkeypatch.setattr("src.api.routes.risk.get_repo", fake_get_repo)


def _renderer(monkeypatch, result):
    """Replace the Chromium renderer with one that returns or raises `result`."""
    calls = []

    async def fake_render(repo_id, repo_name):
        calls.append((repo_id, repo_name))
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr("src.api.routes.risk.render_report_pdf", fake_render)
    return calls


def test_returns_pdf_with_download_filename(known_repo, monkeypatch):
    calls = _renderer(monkeypatch, FAKE_PDF)

    response = _get(f"/api/repos/{REPO_ID}/report.pdf")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    disposition = response.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="cortex-tartley-colorama-risk-report-')
    assert disposition.endswith('.pdf"')
    assert calls == [(REPO_ID, "tartley/colorama")]


def test_unknown_repo_is_404(known_repo, monkeypatch):
    calls = _renderer(monkeypatch, FAKE_PDF)

    response = _get(f"/api/repos/{uuid.uuid4()}/report.pdf")

    assert response.status_code == 404
    assert calls == []  # never starts a browser for a repo that doesn't exist


def test_invalid_repo_id_is_422(monkeypatch):
    _renderer(monkeypatch, FAKE_PDF)
    assert _get("/api/repos/not-a-uuid/report.pdf").status_code == 422


def test_missing_renderer_is_503(known_repo, monkeypatch):
    _renderer(monkeypatch, PdfRendererUnavailable("Playwright is not installed"))

    response = _get(f"/api/repos/{REPO_ID}/report.pdf")

    assert response.status_code == 503
    assert "playwright install chromium" in response.json()["detail"]


def test_render_failure_is_502(known_repo, monkeypatch):
    _renderer(monkeypatch, PdfRenderFailed("Report page not ready: timeout"))

    response = _get(f"/api/repos/{REPO_ID}/report.pdf")

    assert response.status_code == 502
    assert "timeout" in response.json()["detail"]


def test_report_filename_slugs_the_repo_name():
    day = datetime.date(2026, 11, 29)
    assert report_filename("tartley/colorama", day) == "cortex-tartley-colorama-risk-report-2026-11-29.pdf"
    assert report_filename("Org/My_Repo.js", day) == "cortex-org-my-repo-js-risk-report-2026-11-29.pdf"


def test_report_page_url_uses_frontend_url_and_uuid(monkeypatch):
    monkeypatch.setattr(pdf_module.settings, "frontend_url", "http://localhost:5173/")
    assert report_page_url(REPO_ID) == f"http://localhost:5173/repos/{REPO_ID}/report?pdf=1"


def test_footer_escapes_the_repo_name():
    footer = pdf_module._footer_template("<script>/x")
    assert "<script>" not in footer
    assert "&lt;script&gt;/x" in footer


@pytest.mark.skipif(
    os.getenv("CORTEX_E2E") != "1",
    reason="Renders a real PDF: needs Chromium, the API and the frontend running. Set CORTEX_E2E=1.",
)
def test_real_render_against_running_app():
    """End to end: the first ingested repo's report, printed by Chromium."""
    repos = httpx.get("http://localhost:8000/api/repos", timeout=10).json()
    assert repos, "ingest a repo first"
    response = httpx.get(f"http://localhost:8000/api/repos/{repos[0]['id']}/report.pdf", timeout=90)
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"%PDF")
