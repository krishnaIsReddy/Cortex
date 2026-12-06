import os
import subprocess
import tempfile

from src.services.ingestion.clone import clone_or_pull

GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@test.com",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@test.com"}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True, env=GIT_ENV).stdout.strip()


def commit(repo, message):
    with open(os.path.join(repo, "file.txt"), "a") as f:
        f.write(message + "\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def make_source(tmp):
    source = os.path.join(tmp, "source")
    os.makedirs(source)
    git(source, "init", "-b", "main")
    commit(source, "first")
    return source


def test_fetch_moves_the_bare_clone_to_new_commits():
    """The bug: a bare clone has no fetch rule, so `git fetch --all` left
    main on the old commit and re-analysis never saw new commits."""
    with tempfile.TemporaryDirectory() as tmp:
        source = make_source(tmp)
        clone = clone_or_pull(source, base_dir=os.path.join(tmp, "repos"))

        new_sha = commit(source, "second")
        assert clone_or_pull(source, base_dir=os.path.join(tmp, "repos")) == clone

        assert git(clone, "rev-parse", "main") == new_sha


def test_fetch_follows_force_pushes_and_deleted_branches():
    with tempfile.TemporaryDirectory() as tmp:
        source = make_source(tmp)
        git(source, "branch", "old-feature")
        commit(source, "to be rewritten")
        clone = clone_or_pull(source, base_dir=os.path.join(tmp, "repos"))

        git(source, "reset", "--hard", "HEAD~1")  # rewrite main's history
        rewritten = commit(source, "rewritten")
        git(source, "branch", "-D", "old-feature")
        clone_or_pull(source, base_dir=os.path.join(tmp, "repos"))

        assert git(clone, "rev-parse", "main") == rewritten
        assert "old-feature" not in git(clone, "branch", "--list")
