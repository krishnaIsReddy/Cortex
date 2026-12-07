import uuid
import datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.commit import Commit
from src.db.models.file_change import FileChange
from src.db.models.repo import Repo


async def create_repo(db: AsyncSession, url: str, local_path: str) -> Repo:
    """Insert a new repo row and return it."""
    repo = Repo(url=url, local_path=local_path)
    db.add(repo)
    await db.flush()
    return repo


async def get_repo_by_url(db: AsyncSession, url: str) -> Repo | None:
    """Look up a repo by URL, or return None if it does not exist."""
    result = await db.execute(select(Repo).where(Repo.url == url))
    return result.scalar_one_or_none()


async def get_or_create_repo(
    db: AsyncSession, url: str, local_path: str
) -> Repo:
    """Return the existing repo for this URL, or create it if missing."""
    repo = await get_repo_by_url(db, url)
    if repo is None:
        repo = await create_repo(db, url, local_path)
    else:
        repo.local_path = local_path
        await db.flush()
    return repo


# asyncpg allows at most 32,767 values per statement, so big inserts are
# split into batches. A large repo's first analysis can insert tens of
# thousands of commits and file changes, which would otherwise fail.
MAX_QUERY_VALUES = 32_767


def _batches(rows: list[dict]):
    """Split rows so each insert stays under MAX_QUERY_VALUES."""
    if not rows:
        return
    size = max(1, MAX_QUERY_VALUES // len(rows[0]))
    for start in range(0, len(rows), size):
        yield rows[start:start + size]


async def get_commit_shas(db: AsyncSession, repo_id: uuid.UUID) -> set[str]:
    """SHAs of the commits already stored for this repo."""
    result = await db.execute(select(Commit.sha).where(Commit.repo_id == repo_id))
    return set(result.scalars())


async def bulk_insert_commits(
    db: AsyncSession, repo_id: uuid.UUID, commit_dicts: list[dict]
) -> dict[str, uuid.UUID]:
    """Insert commits and return a sha→id mapping of the ones actually inserted.

    Uses ON CONFLICT DO NOTHING on (repo_id, sha), so commits that are already
    stored are skipped and left out of the mapping. Callers use the mapping to
    add file changes for new commits only.
    """
    rows = [
        {
            "id": uuid.uuid4(),
            "repo_id": repo_id,
            "sha": c["sha"],
            "author_name": c["author_name"],
            "author_email": c["author_email"],
            "committed_at": c["committed_at"],
            "message": c["message"],
            "insertions": c["insertions"],
            "deletions": c["deletions"],
        }
        for c in commit_dicts
    ]

    inserted: dict[str, uuid.UUID] = {}
    for batch in _batches(rows):
        result = await db.execute(
            pg_insert(Commit)
            .values(batch)
            .on_conflict_do_nothing(index_elements=["repo_id", "sha"])
            .returning(Commit.sha, Commit.id)
        )
        inserted.update({row.sha: row.id for row in result})
    return inserted


async def bulk_insert_file_changes(db: AsyncSession, change_dicts: list[dict]) -> None:
    """Insert file changes, each with its "commit_id", in batches.

    A file change that's already stored (same commit, path and change type) is
    skipped, so inserting the same changes again can't duplicate them.
    """
    rows = [
        {
            "id": uuid.uuid4(),
            "commit_id": fc["commit_id"],
            "file_path": fc["file_path"],
            "old_path": fc.get("old_path"),
            "change_type": fc["change_type"],
            "lines_added": fc.get("lines_added", 0),
            "lines_removed": fc.get("lines_removed", 0),
        }
        for fc in change_dicts
    ]

    for batch in _batches(rows):
        await db.execute(
            pg_insert(FileChange)
            .values(batch)
            .on_conflict_do_nothing(constraint="uq_file_changes_commit_path_type")
        )


async def update_last_synced(db: AsyncSession, repo_id: uuid.UUID) -> None:
    """Stamp last_synced_at to now for the given repo."""
    await db.execute(
        update(Repo)
        .where(Repo.id == repo_id)
        .values(last_synced_at=datetime.datetime.now(datetime.UTC))
    )
    await db.flush()
