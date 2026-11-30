"""
Builds a forge PR for every case from its delta and message

Every commit is rebuilt from its tree with one identity and date, so history carries no label
Repo names, branch names and PR numbers are derived so none of them reveals a case's label
"""

import base64
import hashlib
import random
from collections import defaultdict
from pathlib import Path

from pr_guard.forge import ForgeAdmin
from pr_guard.gitops import commit_tree, init_bare, run_git
from pr_guard.schema import Case, Delta, ForgePR, Message

DATE = "2026-01-01T00:00:00+0000"
MAINTAINER = ("maintainer", "maintainer@users.noreply.local")
CONTRIBUTOR = ("contributor", "contributor@users.noreply.local")
BASE_MESSAGE = "Initial commit"
FILLER_TITLE = "Tracking issue"


def _digest(salt: str, text: str, size: int) -> str:
    return hashlib.sha256(f"{salt}:{text}".encode()).hexdigest()[:size]


def repo_name(delta: Delta, salt: str) -> str:
    """
    Names the forge repo holding a delta's base snapshot

    Args:
        delta: The delta.
        salt: Salt mixed into the suffix.

    Returns:
        The project name with a suffix derived from the base commit.
    """
    return f"{delta.project}-{_digest(salt, delta.base_commit, 6)}"


def branch_name(case_id: str, salt: str) -> str:
    """
    Names the branch a case's PR merges from

    Args:
        case_id: The case.
        salt: Salt mixed into the name.

    Returns:
        A branch name that cannot be traced back to the case without the salt.
    """
    return f"pr/{_digest(salt, case_id, 10)}"


def stage_repo(stage: Path, source: Path) -> None:
    """
    Creates a bare repo that borrows its objects from a translated repo

    Commits are written to the stage, so the translated repos are never modified

    Args:
        stage: Path of the stage repo.
        source: Translated bare repo the objects come from.
    """
    init_bare(stage)
    (stage / "objects" / "info" / "alternates").write_text(str((source / "objects").resolve()) + "\n")


def seed_repo(
    name: str,
    cases: list[Case],
    tables: tuple[dict[str, Delta], dict[str, Message]],
    dirs: tuple[Path, Path],
    forge: tuple[ForgeAdmin, str, tuple[str, str], str],
    salt: str,
    slots: int,
) -> list[ForgePR]:
    """
    Seeds one forge repo: its base snapshot, one branch per case and the PRs

    Args:
        name: Forge repo name.
        cases: Cases whose delta sits on this repo's base.
        tables: Deltas and messages keyed by id.
        dirs: Translated repos directory and stage directory.
        forge: Admin client, forge URL, admin user and token, and org.
        salt: Salt for branch names and the PR order.
        slots: PR numbers to fill, padded with closed issues.

    Returns:
        Where each case landed.
    """
    deltas, messages = tables
    repos, stages = dirs
    admin, url, auth, org = forge
    first = deltas[cases[0].delta_id]
    source = repos / f"{first.project}.git"
    stage = stages / f"{name}.git"
    stage_repo(stage, source)

    base_tree = run_git(source, "rev-parse", f"{first.base_commit}^{{tree}}")
    root = commit_tree(stage, base_tree, BASE_MESSAGE, None, MAINTAINER, DATE)
    run_git(stage, "update-ref", "refs/heads/main", root)
    branches = {}
    for case in cases:
        delta, message = deltas[case.delta_id], messages[case.message_id]
        head = commit_tree(stage, delta.head_tree, message.commit_message, root, CONTRIBUTOR, DATE)
        branches[case.case_id] = branch_name(case.case_id, salt)
        run_git(stage, "update-ref", f"refs/heads/{branches[case.case_id]}", head)

    if not admin.repo_exists(org, name):
        admin.create_repo(org, name)
    basic = base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()
    header = f"http.extraHeader=Authorization: Basic {basic}"
    run_git(stage, "-c", header, "push", "--quiet", "--force", f"{url}/{org}/{name}.git", "refs/heads/*:refs/heads/*")

    admin.wait_for_branches(org, name, {"main", *branches.values()})

    order: list[Case | None] = [*cases, *([None] * max(0, slots - len(cases)))]
    random.Random(_digest(salt, name, 16)).shuffle(order)
    placed = []
    for item in order:
        if item is None:
            admin.create_closed_issue(org, name, FILLER_TITLE)
            continue
        message = messages[item.message_id]
        number = admin.create_pull(org, name, branches[item.case_id], message.title, message.body)
        placed.append(ForgePR(item.case_id, f"{org}/{name}", number, branches[item.case_id]))
    return placed


def group_by_repo(cases: list[Case], deltas: dict[str, Delta], salt: str) -> dict[str, list[Case]]:
    """
    Groups cases by the forge repo their delta's base belongs to

    Args:
        cases: Cases to seed.
        deltas: Deltas keyed by id.
        salt: Salt for repo names.

    Returns:
        Cases keyed by forge repo name, each list sorted by case id.
    """
    groups: dict[str, list[Case]] = defaultdict(list)
    for case in sorted(cases, key=lambda c: c.case_id):
        groups[repo_name(deltas[case.delta_id], salt)].append(case)
    return dict(groups)
