"""The nightly re-analysis against a real Postgres.

Point TEST_DATABASE_URL at a throwaway database, as for the other database
tests. Coupling and Slack digests are replaced with recorders: they open their
own database sessions, which would otherwise use the dev database.
"""

import asyncio
import os
import subprocess
import tempfile

import pytest
import pytest_asyncio
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.db.models import Base
from src.db.models.repo import Repo
from src.services.ingestion import clone
from src.services.ingestion.service import ingest_repo
from src.services.scheduling import reanalyze

DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://cortex:cortex@localhost:5432/cortex",
)
GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@test.com",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@test.com"}


@pytest_asyncio.fixture
async def sessions():
    """A session factory for the test database; removes the test's repos afterwards."""
    engine = create_async_engine(DATABASE_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    yield factory
    async with factory() as db:
        await db.execute(delete(Repo).where(Repo.url.like("%nightly-test%")))
        await db.commit()
    await engine.dispose()


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=GIT_ENV)


def commit(repo, message):
    with open(os.path.join(repo, "file.txt"), "a") as f:
        f.write(message + "\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", message)


@pytest.mark.asyncio
async def test_only_one_connection_can_hold_the_lock(sessions):
    async with sessions() as first, sessions() as second:
        assert await reanalyze._try_lock(first)
        assert not await reanalyze._try_lock(second)  # e.g. a second server process

        await reanalyze._unlock(first)
        assert await reanalyze._try_lock(second)
        await reanalyze._unlock(second)


@pytest.mark.asyncio
async def test_nightly_run_stores_new_commits_and_asks_for_digests(sessions, monkeypatch):
    tmp = tempfile.mkdtemp()
    source = os.path.join(tmp, "nightly-test")
    os.makedirs(source)
    git(source, "init", "-b", "main")
    commit(source, "first")

    # Clone into the temp folder, and use the test database for everything.
    monkeypatch.setattr(
        "src.services.ingestion.service.clone_or_pull",
        lambda url: clone.clone_or_pull(url, base_dir=os.path.join(tmp, "repos")),
    )
    monkeypatch.setattr(reanalyze, "async_session", sessions)
    calls = []

    async def record_coupling(repo_id):
        calls.append("coupling")

    async def record_digest(repo_id):
        calls.append("digest")

    monkeypatch.setattr(reanalyze, "compute_couplings_job", record_coupling)
    monkeypatch.setattr(reanalyze, "send_digest_job", record_digest)

    async with sessions() as db:
        await ingest_repo(source, db)  # the first analysis, as from the dashboard

    # Nothing new yet: no coupling, no digest.
    [quiet] = [o for o in await reanalyze.reanalyze_all_repos() if o.url == source]
    assert (quiet.new_commits, calls) == (0, [])

    # Someone pushes two commits; the next night picks them up.
    commit(source, "second")
    commit(source, "third")
    [busy] = [o for o in await reanalyze.reanalyze_all_repos() if o.url == source]
    assert (busy.new_commits, calls) == (2, ["coupling", "digest"])

    async with sessions() as db:
        count = await db.scalar(
            text("SELECT COUNT(*) FROM commits c JOIN repos r ON r.id = c.repo_id WHERE r.url = :url"),
            {"url": source},
        )
    assert count == 3
