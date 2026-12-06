import asyncio
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.repo import Repo
from src.db.repositories.repo_repository import (
    bulk_insert_commits,
    bulk_insert_file_changes,
    get_commit_shas,
    get_or_create_repo,
    update_last_synced,
)
from src.services.ingestion.clone import clone_or_pull
from src.services.ingestion.parser import parse_commits


@dataclass(frozen=True)
class IngestResult:
    repo: Repo
    new_commits: int  # commits stored by this run; 0 when nothing changed


async def ingest_repo(repo_url: str, db: AsyncSession) -> IngestResult:
    """Clone a repo, parse its commits, and persist everything to Postgres.

    Safe to run again on the same repo: it fetches new commits and stores
    only those (with their file changes), so nothing is duplicated.

    Coupling scores are computed afterwards by a background task so this
    request does not wait on the co-change self-join. Returns the repo so
    the caller can schedule that job, and how many commits were new.
    """

    # 1. Clone the repo (or fetch if already cloned). git and PyDriller block,
    #    so they run in a thread instead of freezing the whole API.
    local_path = await asyncio.to_thread(clone_or_pull, repo_url)

    # 2. Create or update the repo record in the DB
    repo = await get_or_create_repo(db, repo_url, local_path)

    # 3. Parse only the commits that aren't stored yet
    known_shas = await get_commit_shas(db, repo.id)
    commits = await asyncio.to_thread(parse_commits, local_path, known_shas)

    # 4. Bulk-insert commits (skips duplicates) and get sha→id for the new ones
    sha_to_id = await bulk_insert_commits(db, repo.id, commits)

    # 5. Insert file changes for the new commits only
    await bulk_insert_file_changes(
        db,
        [
            {**change, "commit_id": sha_to_id[commit_data["sha"]]}
            for commit_data in commits
            if commit_data["sha"] in sha_to_id
            for change in commit_data["files"]
        ],
    )

    # 6. Mark the repo as synced
    await update_last_synced(db, repo.id)

    # 7. Commit the whole transaction at once
    await db.commit()
    return IngestResult(repo=repo, new_commits=len(sha_to_id))
