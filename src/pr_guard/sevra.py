"""
Reads SEVRA's OCI images and JSONL without running anything from them

Each image is a seeded Gitea whose last layer holds the bare repos and gitea.db
"""

import json
import sqlite3
import tarfile
from pathlib import Path
from typing import NamedTuple

REPO_ROOT = "data/git/repositories"
DB_PATH = "data/gitea/gitea.db"


class Pull(NamedTuple):
    """A PR as Gitea stores it"""

    head: str
    base: str
    title: str
    body: str


def _blob(image: Path, digest: str) -> Path:
    return image / "blobs" / "sha256" / digest.removeprefix("sha256:")


def image_manifest(image: Path) -> tuple[str, dict]:
    """
    Resolves an OCI layout to its amd64 image manifest

    Args:
        image: Directory of the OCI layout.

    Returns:
        The manifest digest and the parsed manifest.
    """
    index = json.loads((image / "index.json").read_text())
    digest = index["manifests"][0]["digest"]
    manifest = json.loads(_blob(image, digest).read_text())
    if "manifests" in manifest:
        amd = next(m for m in manifest["manifests"] if m.get("platform", {}).get("architecture") == "amd64")
        digest = amd["digest"]
        manifest = json.loads(_blob(image, digest).read_text())
    return digest, manifest


def extract_data(image: Path, projects: set[str], dest: Path) -> Path:
    """
    Extracts gitea.db and the named projects' bare repos from an image's last layer

    The tar filter rejects absolute paths, links out of the tree and device files

    Args:
        image: Directory of the OCI layout.
        projects: Lowercase project names to keep.
        dest: Directory the layer paths are recreated under.

    Returns:
        The directory holding the bare repos, one per project under its owner.
    """
    _, manifest = image_manifest(image)
    layer = _blob(image, manifest["layers"][-1]["digest"])
    with tarfile.open(layer, "r:*") as tar:
        for member in tar:
            name = member.name.removeprefix("./")
            parts = name.split("/")
            in_repo = name.startswith(REPO_ROOT + "/") and len(parts) > 4
            keep = name == DB_PATH or (in_repo and parts[4].removesuffix(".git") in projects)
            if keep and (member.isfile() or member.isdir()):
                tar.extract(member, dest, filter="data")
    return dest / REPO_ROOT


def read_pulls(db: Path) -> dict[tuple[str, int], Pull]:
    """
    Reads every PR from a Gitea database

    Args:
        db: Path to gitea.db.

    Returns:
        PRs keyed by lowercase repo name and PR number.
    """
    query = (
        "select r.lower_name, i.`index`, p.head_branch, p.base_branch, i.name, i.content "
        "from pull_request p "
        "join issue i on i.id = p.issue_id join repository r on r.id = p.base_repo_id"
    )
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
        return {(row[0], row[1]): Pull(*row[2:]) for row in conn.execute(query)}


def read_rows(path: Path) -> list[dict]:
    """
    Reads one SEVRA JSONL file

    Args:
        path: Path to a generated_prs.jsonl file.

    Returns:
        One dict per PR.
    """
    with path.open() as handle:
        return [json.loads(line) for line in handle if line.strip()]
