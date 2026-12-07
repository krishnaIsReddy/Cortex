from pydriller import Repository as PDRepository


def _normalize_path(path: str | None) -> str | None:
    """Store paths with forward slashes so Windows checkouts match the dashboard."""
    if path is None:
        return None
    return path.replace("\\", "/")


def parse_commits(local_repo_path: str, skip_hashes: set[str] | frozenset[str] = frozenset()) -> list[dict]:
    """Walk every commit in the repo via PyDriller and return structured dicts.

    Each dict contains commit metadata plus a 'files' list of per-file changes.
    Commits in `skip_hashes` (already stored) are left out. They're skipped before
    their changed files and line counts are read, which is where PyDriller
    spends its time, so re-analyzing a repo costs about as much as its new commits.
    """
    results = []

    for commit in PDRepository(local_repo_path).traverse_commits():
        if commit.hash in skip_hashes:
            continue

        commit_data = {
            "sha": commit.hash,
            "author_name": commit.author.name,
            "author_email": commit.author.email,
            "committed_at": commit.committer_date,
            "message": commit.msg,
            "insertions": commit.insertions,
            "deletions": commit.deletions,
            "files": [],
        }

        for mod in commit.modified_files:
            commit_data["files"].append({
                "file_path": _normalize_path(mod.new_path or mod.old_path),
                "old_path": _normalize_path(mod.old_path),
                "change_type": mod.change_type.name,
                "lines_added": mod.added_lines,
                "lines_removed": mod.deleted_lines,
            })

        results.append(commit_data)

    return results
