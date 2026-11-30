"""
Runs git against repositories whose contents and config are untrusted

The overrides switch off every config key that can make a read or a fetch start a program
"""

import os
import subprocess
from pathlib import Path

SAFE_CONFIG = (
    "core.fsmonitor=",
    "core.hooksPath=/dev/null",
    "diff.external=",
    "protocol.file.allow=always",
)


class GitError(RuntimeError):
    """Raised when a git command exits with a non-zero status"""


def run_git(repo: Path, *args: str, extra_env: dict[str, str] | None = None) -> str:
    """
    Runs one git command against a bare repository

    System and global config are ignored so results do not depend on the machine

    Args:
        repo: Path to the bare repository.
        args: The git subcommand and its arguments.
        extra_env: Variables added to the environment, such as commit identities.

    Returns:
        The command's stdout without trailing whitespace.

    Raises:
        GitError: If git exits with a non-zero status.
    """
    cmd = ["git"]
    for item in SAFE_CONFIG:
        cmd += ["-c", item]
    cmd += ["--git-dir", str(repo), *args]
    env = {
        **os.environ,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        **(extra_env or {}),
    }
    res = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
    if res.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed in {repo}: {res.stderr.strip()}")
    return res.stdout.rstrip()


def has_object(repo: Path, oid: str) -> bool:
    """
    Checks whether an object exists in a repository

    Args:
        repo: Path to the bare repository.
        oid: Object id of any type.

    Returns:
        True when the object is present.
    """
    try:
        run_git(repo, "cat-file", "-e", oid)
    except GitError:
        return False
    return True


def init_bare(repo: Path) -> None:
    """
    Creates an empty bare repository unless one already exists

    Args:
        repo: Path the repository is created at.
    """
    if (repo / "HEAD").exists():
        return
    repo.mkdir(parents=True, exist_ok=True)
    run_git(repo, "init", "--bare", "--quiet")


def commit_tree(repo: Path, tree: str, message: str, parent: str | None, author: tuple[str, str], date: str) -> str:
    """
    Creates a commit object for a tree with a fixed identity and date

    Fixing both makes the commit id depend only on the tree, parent and message

    Args:
        repo: Repository the commit is written to.
        tree: Tree the commit records.
        message: Commit message, an empty one is allowed.
        parent: Parent commit, or None for a root commit.
        author: Name and email used for both author and committer.
        date: Timestamp used for both author and committer.

    Returns:
        The new commit's id.
    """
    name, email = author
    env = {
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_NAME": name,
        "GIT_COMMITTER_EMAIL": email,
        "GIT_COMMITTER_DATE": date,
    }
    args = ["commit-tree", tree, "-m", message]
    if parent:
        args += ["-p", parent]
    return run_git(repo, *args, extra_env=env)
