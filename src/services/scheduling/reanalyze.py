"""Re-analyze every repo and send Slack digests for the ones that changed.

Runs every night (see scheduler.py), so Slack channels hear about files that
newly became high-risk without anyone opening the dashboard and clicking
Analyze. To run it once by hand:

    python -m src.services.scheduling.reanalyze

Repos are handled one at a time, each in its own database session. A repo
with no new commits is skipped after the fetch: its scores can't have
changed, so there's no coupling to recompute and no digest to send. A repo
that fails (e.g. it was deleted on GitHub) is logged and the run moves on.
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.repositories.risk_repository import list_repos
from src.db.session import async_session
from src.services.alerting.service import send_digest_job
from src.services.ingestion.service import ingest_repo
from src.services.scoring.coupling_jobs import compute_couplings_job, mark_coupling_pending

logger = logging.getLogger(__name__)

# Postgres advisory lock id for this job. With several server processes,
# each runs its own scheduler; only the one that takes the lock does the work.
# Any constant works, as long as nothing else in the app uses it.
REANALYZE_LOCK_ID = 7_301_224_001


@dataclass(frozen=True)
class RepoOutcome:
    repo_id: uuid.UUID
    url: str
    new_commits: int | None = None  # None when the repo failed
    error: str | None = None


async def _try_lock(db: AsyncSession) -> bool:
    """Take the job's lock for this connection, without waiting."""
    return await db.scalar(select(func.pg_try_advisory_lock(REANALYZE_LOCK_ID)))


async def _unlock(db: AsyncSession) -> None:
    await db.scalar(select(func.pg_advisory_unlock(REANALYZE_LOCK_ID)))


async def _reanalyze_repo(repo_id: uuid.UUID, url: str) -> RepoOutcome:
    """Fetch and store the repo's new commits; if there are any, recompute
    coupling and send its Slack digests."""
    async with async_session() as db:
        result = await ingest_repo(url, db)

    if result.new_commits:
        mark_coupling_pending(repo_id)
        await compute_couplings_job(repo_id)
        await send_digest_job(repo_id)  # only sends files that newly became high-risk
    return RepoOutcome(repo_id, url, new_commits=result.new_commits)


async def reanalyze_all_repos() -> list[RepoOutcome] | None:
    """Re-analyze every repo. Returns what happened to each, or None if
    another process is already running the job."""
    # This session holds the lock for the whole run (the lock belongs to its
    # database connection, which is released if the process dies).
    async with async_session() as lock_db:
        if not await _try_lock(lock_db):
            logger.info("Nightly re-analysis skipped: another process is running it")
            return None
        try:
            repos = [(repo.id, repo.url) for repo in await list_repos(lock_db)]
            logger.info("Nightly re-analysis of %d repos started", len(repos))

            outcomes = []
            for repo_id, url in repos:
                try:
                    outcome = await _reanalyze_repo(repo_id, url)
                    logger.info("Re-analyzed %s: %d new commits", url, outcome.new_commits)
                except Exception as err:
                    logger.exception("Re-analysis of %s failed", url)
                    outcome = RepoOutcome(repo_id, url, error=f"{type(err).__name__}: {err}")
                outcomes.append(outcome)

            changed = sum(1 for outcome in outcomes if outcome.new_commits)
            failed = sum(1 for outcome in outcomes if outcome.error)
            logger.info(
                "Nightly re-analysis finished: %d repos, %d with new commits, %d failed",
                len(outcomes), changed, failed,
            )
            return outcomes
        finally:
            await _unlock(lock_db)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    results = asyncio.run(reanalyze_all_repos())
    if results is None:
        print("Another process is already running the re-analysis.")
    else:
        for outcome in results:
            status = outcome.error or f"{outcome.new_commits} new commits"
            print(f"{outcome.url}: {status}")
