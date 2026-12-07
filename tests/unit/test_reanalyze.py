import asyncio
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from src.services.scheduling import reanalyze
from src.services.scheduling.reanalyze import reanalyze_all_repos

QUIET = SimpleNamespace(id=uuid.uuid4(), url="https://github.com/org/quiet")
BUSY = SimpleNamespace(id=uuid.uuid4(), url="https://github.com/org/busy")
GONE = SimpleNamespace(id=uuid.uuid4(), url="https://github.com/org/deleted")


class FakeWorld:
    """Stands in for the database, ingestion, coupling and Slack."""

    def __init__(self, repos, new_commits, lock_free=True):
        self.repos = repos
        self.new_commits = new_commits  # url -> count, or an exception to raise
        self.lock_free = lock_free
        self.calls = []

    def install(self, monkeypatch):
        @asynccontextmanager
        async def async_session():
            yield None

        async def try_lock(db):
            self.calls.append("lock")
            return self.lock_free

        async def unlock(db):
            self.calls.append("unlock")

        async def list_repos(db):
            return self.repos

        async def ingest_repo(url, db):
            self.calls.append(("ingest", url))
            outcome = self.new_commits[url]
            if isinstance(outcome, Exception):
                raise outcome
            return SimpleNamespace(new_commits=outcome)

        async def compute_couplings_job(repo_id):
            self.calls.append(("coupling", repo_id))

        async def send_digest_job(repo_id):
            self.calls.append(("digest", repo_id))

        for name, fake in {
            "async_session": async_session,
            "_try_lock": try_lock,
            "_unlock": unlock,
            "list_repos": list_repos,
            "ingest_repo": ingest_repo,
            "compute_couplings_job": compute_couplings_job,
            "send_digest_job": send_digest_job,
            "mark_coupling_pending": lambda repo_id: None,
        }.items():
            monkeypatch.setattr(reanalyze, name, fake)
        return self


def run(coro):
    return asyncio.run(coro)


def test_only_repos_with_new_commits_get_coupling_and_digests(monkeypatch):
    world = FakeWorld([QUIET, BUSY], {QUIET.url: 0, BUSY.url: 3}).install(monkeypatch)

    outcomes = run(reanalyze_all_repos())

    assert [(o.url, o.new_commits) for o in outcomes] == [(QUIET.url, 0), (BUSY.url, 3)]
    assert ("coupling", BUSY.id) in world.calls and ("digest", BUSY.id) in world.calls
    assert ("coupling", QUIET.id) not in world.calls and ("digest", QUIET.id) not in world.calls


def test_a_failing_repo_does_not_stop_the_others(monkeypatch):
    world = FakeWorld(
        [GONE, BUSY], {GONE.url: RuntimeError("repository not found"), BUSY.url: 1}
    ).install(monkeypatch)

    outcomes = run(reanalyze_all_repos())

    assert outcomes[0].error == "RuntimeError: repository not found"
    assert outcomes[0].new_commits is None
    assert (outcomes[1].new_commits, outcomes[1].error) == (1, None)
    assert ("digest", BUSY.id) in world.calls


def test_another_process_running_it_means_nothing_happens(monkeypatch):
    world = FakeWorld([BUSY], {BUSY.url: 1}, lock_free=False).install(monkeypatch)

    assert run(reanalyze_all_repos()) is None
    assert world.calls == ["lock"]  # no ingest, and nothing to unlock


def test_the_lock_is_released_even_if_listing_repos_fails(monkeypatch):
    world = FakeWorld([], {}).install(monkeypatch)

    async def broken_list_repos(db):
        raise ConnectionError("database went away")

    monkeypatch.setattr(reanalyze, "list_repos", broken_list_repos)

    with pytest.raises(ConnectionError):
        run(reanalyze_all_repos())
    assert world.calls == ["lock", "unlock"]
