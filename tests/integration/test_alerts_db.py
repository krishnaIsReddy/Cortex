"""Slack digest flow against a real Postgres.

Subscribes channels and runs digests with the real alert queries and a fake
Slack, inside a transaction that's rolled back, so nothing is left behind. The tables must
exist (run `alembic upgrade head`); this test doesn't create them.

Point TEST_DATABASE_URL at a throwaway database, as for the other database
tests:

    TEST_DATABASE_URL=postgresql+asyncpg://cortex:cortex@localhost:5432/cortex_test \\
        pytest tests/integration/test_alerts_db.py
"""

import datetime
import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.db.models.alert import AlertedFile, AlertSubscription
from src.db.models.commit import Commit
from src.db.models.file_change import FileChange
from src.db.models.repo import Repo
from src.db.repositories.alert_repository import get_alerted_paths, list_subscriptions
from src.services.alerting.notifiers.base import SendResult
from src.services.alerting.service import (
    SubscriptionError,
    run_digests,
    send_test_message,
    subscribe_channel,
    unsubscribe_channel,
)

DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://cortex:cortex@localhost:5432/cortex",
)
WEBHOOK = "https://hooks.slack.com/services/T0/B0/X"
OTHER_WEBHOOK = "https://hooks.slack.com/services/T0/B1/Y"


@pytest_asyncio.fixture
async def db():
    """A session whose changes are rolled back at the end."""
    engine = create_async_engine(DATABASE_URL, echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        yield session
        await session.rollback()
    await engine.dispose()


class FakeSlack:
    def __init__(self, broken=()):
        self.messages = []
        self.broken = set(broken)  # webhooks that reject messages

    def send(self, destination, message):
        if destination in self.broken:
            return SendResult(False, "the channel is archived (HTTP 410)")
        self.messages.append((destination, message["text"]))
        return SendResult(True)


async def add_repo(db: AsyncSession) -> uuid.UUID:
    repo = Repo(url=f"https://github.com/test/alerts-{uuid.uuid4().hex[:8]}")
    db.add(repo)
    await db.flush()
    return repo.id


async def add_commit(db, repo_id, author, day, changes):
    """changes: {path: lines added}."""
    commit = Commit(
        repo_id=repo_id,
        sha=uuid.uuid4().hex + "00000000",
        author_name=author,
        author_email=f"{author}@x.com",
        committed_at=datetime.datetime(2026, 1, day, tzinfo=datetime.timezone.utc),
        message=f"{author} on day {day}",
        insertions=sum(changes.values()),
        deletions=0,
    )
    db.add(commit)
    await db.flush()
    for path, lines in changes.items():
        db.add(FileChange(commit_id=commit.id, file_path=path, change_type="MODIFY", lines_added=lines, lines_removed=0))
    await db.flush()


def statuses(results):
    return [(r.channel_label, r.status, r.files) for r in results]


@pytest.mark.asyncio
async def test_channels_get_a_baseline_then_only_new_high_risk_files(db):
    repo_id = await add_repo(db)
    await add_commit(db, repo_id, "ana", 1, {"a.py": 100, "b.py": 50})
    await add_commit(db, repo_id, "ben", 2, {"b.py": 50})
    slack = FakeSlack()

    # Subscribing sends the baseline (a.py: ana wrote all of it) and saves the channel.
    sub = await subscribe_channel(db, repo_id, WEBHOOK, "#backend", "ana", slack)
    assert "now watching" in slack.messages[-1][1]
    assert await get_alerted_paths(db, sub.id) == {"a.py"}
    with pytest.raises(SubscriptionError):  # same webhook twice
        await subscribe_channel(db, repo_id, WEBHOOK, "#again", "ben", slack)

    # Nothing changed: nothing sent.
    assert statuses(await run_digests(db, repo_id, slack)) == [("#backend", "nothing_new", [])]

    # ben takes over b.py; a second channel joins afterwards.
    await add_commit(db, repo_id, "ben", 3, {"b.py": 500})
    await subscribe_channel(db, repo_id, OTHER_WEBHOOK, "#leads", "ben", slack)
    assert statuses(await run_digests(db, repo_id, slack)) == [
        ("#backend", "digest_sent", ["b.py"]),
        ("#leads", "nothing_new", []),  # its baseline already listed b.py
    ]
    webhook, text = slack.messages[-1]
    assert webhook == WEBHOOK and text.startswith("Cortex: 1 file in test/alerts-")

    # Others join a.py: it drops below 0.7 and both channels forget it.
    await add_commit(db, repo_id, "cat", 4, {"a.py": 100})
    await add_commit(db, repo_id, "dan", 5, {"a.py": 100})
    await run_digests(db, repo_id, slack)
    assert await get_alerted_paths(db, sub.id) == {"b.py"}


@pytest.mark.asyncio
async def test_removing_a_channel_or_repo_deletes_its_history(db):
    repo_id = await add_repo(db)
    await add_commit(db, repo_id, "ana", 1, {"a.py": 10})
    first = await subscribe_channel(db, repo_id, WEBHOOK, "#backend", "ana", FakeSlack())
    second = await subscribe_channel(db, repo_id, OTHER_WEBHOOK, "#leads", "ana", FakeSlack())

    await unsubscribe_channel(db, repo_id, first.id, "ana")
    assert [s.channel_label for s in await list_subscriptions(db, repo_id)] == ["#leads"]
    assert await get_alerted_paths(db, first.id) == set()

    # Deleted with SQL like the app does (risk_repository.delete_repo); the
    # database's ON DELETE CASCADE removes the channels and their history.
    second_id = second.id  # read before expire_all(), which would make it reload
    await db.execute(delete(Repo).where(Repo.id == repo_id))
    db.expire_all()
    assert (await db.execute(select(AlertSubscription).where(AlertSubscription.repo_id == repo_id))).first() is None
    assert (await db.execute(select(AlertedFile).where(AlertedFile.subscription_id == second_id))).first() is None


@pytest.mark.asyncio
async def test_delivery_failures_are_saved_and_cleared(db):
    repo_id = await add_repo(db)
    await add_commit(db, repo_id, "ana", 1, {"a.py": 10})
    slack = FakeSlack()
    sub = await subscribe_channel(db, repo_id, WEBHOOK, "#backend", "ana", slack)
    sub_id = sub.id

    async def stored():
        """The channel's status as saved in the database, not the cached object."""
        db.expire_all()
        [saved] = await list_subscriptions(db, repo_id)
        return saved.failure_count, saved.last_error, saved.last_delivered_at is not None

    assert await stored() == (0, None, True)

    # The webhook breaks: a new high-risk file can't be delivered.
    await add_commit(db, repo_id, "ana", 2, {"b.py": 10})
    slack.broken = {WEBHOOK}
    await run_digests(db, repo_id, slack)
    assert await stored() == (1, "the channel is archived (HTTP 410)", True)

    # It's fixed, and a test message clears the failure.
    slack.broken = set()
    await send_test_message(db, repo_id, sub_id, slack)
    assert await stored() == (0, None, True)

