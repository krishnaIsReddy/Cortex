"""Module-level ownership: scores a directory as a single unit.

Why this isn't just a summary of the per-file scores
----------------------------------------------------
Counting how many of a folder's files are High risk answers a different
question, and it is wrong in both directions:

  - Ten files, each written entirely by a different person. Every file scores
    1.0, so the folder looks like the riskiest thing in the repo. In fact ten
    people know that module; losing any one of them costs one file.

  - One author wrote 90% of the lines spread across all ten files, with the
    rest thin on top. No individual file need be High. The folder looks calm.
    That author leaving takes the whole module's knowledge with them.

A module's risk is its top author's share of the module's lines, so the
contributions have to be pooled across the directory and scored once. The risk
report only carries per-file shares, which cannot be recombined into that
number, so this works from the raw contributions instead.

Approach
--------
Every contribution is re-filed under each of its parent directories, and the
result is scored with ownership.score_files. Grouping there is by path, so
grouping by directory falls out of it: recency decay, bot filtering, generated
files and author display names all behave exactly as they do per file, and
stay tested in one place.

A file at "src/api/routes/auth.py" counts toward "src", "src/api" and
"src/api/routes", so the dashboard can show risk at whichever depth is useful.
A directory holding one scored file gets that file's score, which is correct.
The repo root is not scored: "who owns this whole repo" is the bus factor the
People tab already reports.
"""

import datetime
from collections import defaultdict
from dataclasses import dataclass, replace

from src.services.scoring.ownership import (
    HALF_LIFE_DAYS,
    AuthorShare,
    Contribution,
    is_bot,
    is_ignored_file,
    normalize_path,
    resolve_display_names,
    score_files,
)


@dataclass(frozen=True)
class ModuleOwnership:
    """Scoring result for one directory, scored as a single unit.

    The same fields as ownership.FileOwnership plus `file_count`, so the
    dashboard can render modules with the components it already has.
    `authors` is sorted largest share first; its length is how many people
    have touched the module at all.
    """

    path: str
    risk_score: float
    top_author: str
    top_author_share: float
    file_count: int
    last_changed_at: datetime.datetime
    authors: list[AuthorShare]


def parent_dirs(file_path: str) -> list[str]:
    """Every directory containing a file, outermost first.

    e.g. "src/api/routes/auth.py" -> ["src", "src/api", "src/api/routes"].
    A file at the repo root has no parent directory, so returns [].
    """
    parts = file_path.split("/")[:-1]
    return ["/".join(parts[: depth + 1]) for depth in range(len(parts))]


def score_modules(
    contributions: list[Contribution], half_life_days: float = HALF_LIFE_DAYS
) -> list[ModuleOwnership]:
    """Score every directory in the repo as one unit, riskiest first.

    Generated files and bot authors are dropped before the roll-up, so they
    can't inflate a module. These are the same ones score_files skips.
    """
    rows = [
        row
        for row in contributions
        if not is_ignored_file(normalize_path(row.file_path))
        and not is_bot(row.author_name, row.author_email)
    ]

    # Re-file each contribution under every directory above it, and remember
    # which files each directory holds, which the roll-up itself loses.
    files_by_module: dict[str, set[str]] = defaultdict(set)
    rolled_up: list[Contribution] = []
    for row in rows:
        path = normalize_path(row.file_path)
        for directory in parent_dirs(path):
            files_by_module[directory].add(path)
            rolled_up.append(replace(row, file_path=directory))

    # score_files already returns riskiest first.
    return [
        ModuleOwnership(
            path=group.path,
            risk_score=group.risk_score,
            top_author=group.top_author,
            top_author_share=group.top_author_share,
            file_count=len(files_by_module[group.path]),
            last_changed_at=group.last_changed_at,
            authors=group.authors,
        )
        for group in score_files(rolled_up, half_life_days, resolve_display_names(rows))
    ]