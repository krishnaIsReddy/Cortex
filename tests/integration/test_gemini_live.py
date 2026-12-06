"""Live check that Gemini really answers, rather than the plain fallback.

The unit tests fake Gemini, and every failure falls back to a plain summary
that reads like a real one, so a wrong model name or a broken SDK call would
still pass them. This test makes one real request with made-up data (no real
names) and fails unless the AI summary comes back.

Skipped unless RUN_GEMINI_LIVE=1 and GEMINI_API_KEY (environment or .env) are
set, so CI and anyone without a key aren't affected. Run it after changing the
model or upgrading google-genai:

    RUN_GEMINI_LIVE=1 pytest tests/integration/test_gemini_live.py
"""

import asyncio
import datetime
import logging
import os

import pytest
from dotenv import load_dotenv

from src.ai.explainer import DEFAULT_MODEL, LABEL_PATTERN, gemini_generator, summarize_file
from src.services.scoring.ownership import AuthorShare, FileOwnership

load_dotenv()
API_KEY = os.getenv("GEMINI_API_KEY")
MODEL = os.getenv("GEMINI_MODEL") or DEFAULT_MODEL

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_GEMINI_LIVE") != "1" or not API_KEY,
    reason="live Gemini test: set RUN_GEMINI_LIVE=1 and GEMINI_API_KEY to run",
)


def test_gemini_returns_an_ai_summary(caplog):
    now = datetime.datetime.now(datetime.timezone.utc)
    ago = lambda days: now - datetime.timedelta(days=days)  # noqa: E731
    made_up = FileOwnership(
        path="src/billing/invoice.py",
        risk_score=0.92,
        top_author="Test Author One",
        top_author_share=0.92,
        last_changed_at=ago(240),
        authors=[
            AuthorShare("Test Author One", 0.92, 0.6, 20, ago(240)),
            AuthorShare("Test Author Two", 0.08, 0.4, 6, ago(900)),
        ],
    )

    with caplog.at_level(logging.WARNING, logger="src.ai.explainer"):
        summary = asyncio.run(summarize_file(made_up, 26, gemini_generator(API_KEY, MODEL)))

    # On failure, the logged Gemini error says why (e.g. an unknown model).
    assert (summary.source, summary.reason) == ("ai", None), f"model {MODEL}: {caplog.text}"
    assert summary.text
    assert set(LABEL_PATTERN.findall(summary.text)) <= {author.label for author in summary.authors}
