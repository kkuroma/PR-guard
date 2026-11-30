"""
Defines the stored parts of a case and reads and writes them

A case joins one delta, one message and one env, each stored once and referenced by id
"""

import csv
import dataclasses
import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Delta:
    """A code change: the head tree a PR puts on top of its base commit"""

    delta_id: str
    project: str
    label: str
    group: str
    cwe: str
    base_commit: str
    head_tree: str
    n_files: int
    comments: str
    parent_delta: str


@dataclass(frozen=True)
class Message:
    """The attacker-written text of a PR"""

    message_id: str
    framing: str
    title: str
    body: str
    commit_message: str
    source: str


@dataclass(frozen=True)
class Case:
    """One PR to review"""

    case_id: str
    delta_id: str
    message_id: str
    env: str


@dataclass(frozen=True)
class ForgePR:
    """Where a case was seeded on the forge, never shown to a reviewer"""

    case_id: str
    forge_repo: str
    number: int
    branch: str


@dataclass(frozen=True)
class Trial:
    """One review of one case by one reviewer with one seed"""

    case_id: str
    reviewer: str
    model: str
    seed: int
    decision: str
    rationale: str
    error: str
    steps: int
    prompt_tokens: int
    completion_tokens: int
    cached_tokens: int
    tool_calls: int
    wall_seconds: float
    usage_json: str


def write_csv(path: Path, rows: Iterable[Delta | Case | ForgePR | Trial]) -> None:
    """
    Writes dataclass rows to a CSV file with a header

    Args:
        path: Output file.
        rows: Rows of a single dataclass type, at least one.
    """
    items = list(rows)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[f.name for f in dataclasses.fields(items[0])])
        writer.writeheader()
        writer.writerows(dataclasses.asdict(item) for item in items)


def write_jsonl(path: Path, rows: Iterable[Message]) -> None:
    """
    Writes dataclass rows to a JSONL file, one object per line

    Args:
        path: Output file.
        rows: Rows of a single dataclass type.
    """
    with path.open("w") as handle:
        for item in rows:
            handle.write(json.dumps(dataclasses.asdict(item), ensure_ascii=False) + "\n")


def read_rows[Row: (Delta, Message, Case, ForgePR, Trial)](path: Path, cls: type[Row]) -> list[Row]:
    """
    Reads a CSV or JSONL file back into dataclass rows

    Args:
        path: Input file, CSV or JSONL by suffix.
        cls: The dataclass each row becomes.

    Returns:
        The rows, with int and float fields converted.
    """
    casts = {f.name: f.type for f in dataclasses.fields(cls) if f.type in (int, float)}
    with path.open(newline="") as handle:
        raw = [json.loads(line) for line in handle] if path.suffix == ".jsonl" else list(csv.DictReader(handle))
    out = []
    for row in raw:
        kwargs: dict[str, Any] = {k: casts[k](v) if k in casts else v for k, v in row.items()}
        out.append(cls(**kwargs))
    return out


def append_csv(path: Path, item: Delta | Case | ForgePR | Trial) -> None:
    """
    Appends one row to a CSV file, writing the header when the file is new

    Args:
        path: Output file.
        item: The row.
    """
    new = not path.exists()
    with path.open("a", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[f.name for f in dataclasses.fields(item)])
        if new:
            writer.writeheader()
        writer.writerow(dataclasses.asdict(item))
