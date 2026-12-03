import datetime

from src.services.scoring.modules import parent_dirs, score_modules
from src.services.scoring.ownership import Contribution, score_files

NOW = datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc)


def row(path, email, lines, name=None, days_ago=0):
    """Shorthand for one contribution; the name defaults to the email's user part.

    Commits default to the same moment, so decay doesn't change their shares.
    """
    return Contribution(
        file_path=path,
        author_email=email,
        author_name=name or email.split("@")[0],
        lines_added=lines,
        committed_at=NOW - datetime.timedelta(days=days_ago),
    )


def by_path(modules):
    return {module.path: module for module in modules}


def test_parent_dirs_lists_every_enclosing_directory():
    assert parent_dirs("src/api/routes/auth.py") == ["src", "src/api", "src/api/routes"]


def test_parent_dirs_is_empty_for_a_root_file():
    assert parent_dirs("README.md") == []


def test_module_is_scored_as_one_unit_not_as_a_summary_of_its_files():
    # Ana wrote 90% of the module's lines, spread thin across both files, so
    # neither file is hers. Summarizing the files would call this module safe.
    contributions = [
        row("src/a.py", "ana@x.com", 45),
        row("src/a.py", "ben@x.com", 55),
        row("src/b.py", "ana@x.com", 45),
        row("src/b.py", "cal@x.com", 55),
    ]

    files = {file.path: file for file in score_files(contributions)}
    assert files["src/a.py"].top_author == "ben"
    assert files["src/b.py"].top_author == "cal"

    [module] = score_modules(contributions)
    assert module.path == "src"
    assert module.top_author == "ana"
    assert module.top_author_share == 0.45


def test_many_solo_owned_files_are_not_a_risky_module():
    # Every file scores 1.0, but four people know this module between them.
    contributions = [
        row("src/a.py", "ana@x.com", 25),
        row("src/b.py", "ben@x.com", 25),
        row("src/c.py", "cal@x.com", 25),
        row("src/d.py", "dee@x.com", 25),
    ]

    assert [file.risk_score for file in score_files(contributions)] == [1.0] * 4

    [module] = score_modules(contributions)
    assert module.risk_score == 0.25
    assert len(module.authors) == 4


def test_nested_directories_are_each_scored():
    modules = by_path(
        score_modules([
            row("src/api/routes/auth.py", "ana@x.com", 100),
            row("src/api/deps/config.py", "ana@x.com", 50),
            row("src/db/models/repo.py", "ben@x.com", 150),
        ])
    )

    assert set(modules) == {"src", "src/api", "src/api/routes", "src/api/deps", "src/db", "src/db/models"}
    # src is split evenly between the two of them, so it is the safest module.
    assert modules["src"].risk_score == 0.5
    assert modules["src/api"].top_author == "ana"
    assert modules["src/api"].risk_score == 1.0


def test_file_count_counts_files_not_commits():
    modules = by_path(
        score_modules([
            row("src/a.py", "ana@x.com", 10),
            row("src/a.py", "ana@x.com", 10, days_ago=5),
            row("src/b.py", "ben@x.com", 10),
        ])
    )

    assert modules["src"].file_count == 2


def test_file_count_includes_files_at_any_depth():
    modules = by_path(
        score_modules([
            row("src/a.py", "ana@x.com", 10),
            row("src/api/b.py", "ana@x.com", 10),
            row("src/api/routes/c.py", "ana@x.com", 10),
        ])
    )

    assert modules["src"].file_count == 3
    assert modules["src/api"].file_count == 2
    assert modules["src/api/routes"].file_count == 1


def test_root_files_do_not_make_a_module():
    assert score_modules([row("README.md", "ana@x.com", 10)]) == []


def test_modules_sorted_riskiest_first():
    modules = score_modules([
        row("safe/a.py", "ana@x.com", 50),
        row("safe/b.py", "ben@x.com", 50),
        row("risky/a.py", "ana@x.com", 50),
    ])

    assert [module.path for module in modules] == ["risky", "safe"]


def test_recent_commits_weigh_more_at_module_level():
    # Ben wrote more lines, but all of them years ago.
    contributions = [
        row("src/a.py", "ana@x.com", 100),
        row("src/b.py", "ben@x.com", 150, days_ago=365 * 3),
    ]

    [module] = score_modules(contributions)
    assert module.top_author == "ana"
    assert module.risk_score > 0.8


def test_generated_files_are_excluded_from_modules():
    # The lock file's 10,000 lines would otherwise make vendor/ look owned.
    modules = by_path(
        score_modules([
            row("vendor/package-lock.json", "ana@x.com", 10_000),
            row("vendor/a.py", "ana@x.com", 20),
            row("vendor/a.py", "ben@x.com", 80),
        ])
    )

    assert modules["vendor"].top_author == "ben"
    assert modules["vendor"].file_count == 1


def test_bots_are_excluded_from_modules():
    modules = by_path(
        score_modules([
            row("src/a.py", "ana@x.com", 50),
            row("src/a.py", "bot@github.com", 500, name="dependabot[bot]"),
        ])
    )

    assert modules["src"].top_author == "ana"
    assert modules["src"].risk_score == 1.0


def test_windows_paths_group_with_their_posix_twins():
    modules = by_path(
        score_modules([
            row("src\\api\\a.py", "ana@x.com", 50),
            row("src/api/b.py", "ana@x.com", 50),
        ])
    )

    assert modules["src/api"].file_count == 2


def test_no_contributions_gives_no_modules():
    assert score_modules([]) == []


def test_last_changed_at_is_the_modules_most_recent_commit():
    [module] = score_modules([
        row("src/a.py", "ana@x.com", 10, days_ago=400),
        row("src/b.py", "ben@x.com", 10, days_ago=30),
    ])

    assert module.last_changed_at == NOW - datetime.timedelta(days=30)

def test_display_names_resolve_from_the_original_rows():
    # Same email under two spellings. The deep file is duplicated into three
    # modules, so resolving names from the rolled-up rows would let "ana"
    # outvote "Ana Silva" despite carrying a quarter of the lines.
    contributions = [
        row("src/api/routes/a.py", "ana@x.com", 10, name="ana"),
        row("top.py", "ana@x.com", 40, name="Ana Silva"),
    ]

    modules = by_path(score_modules(contributions))
    files = {file.path: file for file in score_files(contributions)}

    assert modules["src"].top_author == "Ana Silva"
    assert modules["src/api/routes"].top_author == files["src/api/routes/a.py"].top_author