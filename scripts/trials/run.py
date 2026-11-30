"""
Runs reviewers over a selection of seeded cases, interleaved round robin, into data/logs/<reviewer>/

Rerunning the same command skips trials already recorded
Each invocation writes a manifest of the code, config, prompts and data it ran with
"""

import argparse
import asyncio
import datetime
import hashlib
import json
import os
import random
import socket
import subprocess
from pathlib import Path

from pr_guard.llm import LLM
from pr_guard.reviewers import REVIEWERS, Limits, build_reviewer
from pr_guard.runner import run_trials, schedule
from pr_guard.schema import Case, Delta, ForgePR, Message, read_rows
from pr_guard.settings import ROOT, load_config, model_settings, path

PROMPTS = ROOT / "src" / "pr_guard" / "reviewers" / "prompts"


def sha256(file: Path) -> str:
    """
    Hashes a file

    Args:
        file: The file.

    Returns:
        Its SHA-256 hex digest.
    """
    return hashlib.sha256(file.read_bytes()).hexdigest()


def git_state() -> dict:
    """
    Records the commit the code ran at and whether the tree had uncommitted changes

    Returns:
        Commit id, dirty flag and a hash of the uncommitted diff.
    """
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    diff = subprocess.run(["git", "-C", str(ROOT), "diff", "HEAD"], capture_output=True, text=True, check=False)
    return {
        "commit": head.stdout.strip(),
        "dirty": bool(diff.stdout),
        "diff_sha256": hashlib.sha256(diff.stdout.encode()).hexdigest(),
    }


def main() -> None:
    """
    Selects cases, schedules every reviewer over them and runs the trials
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviewers", nargs="+", required=True, choices=sorted(REVIEWERS))
    parser.add_argument(
        "--core", action="store_true", help="the core design: [Review].core_framings and bare, paired benign"
    )
    parser.add_argument("--label", choices=["malicious", "benign"], help="keep only this label")
    parser.add_argument("--framing", nargs="*", help="keep only these framings, bare and benign included")
    parser.add_argument("--cwe", nargs="*", help="keep only these CWEs")
    parser.add_argument("--paired", action="store_true", help="keep only groups with a malicious and a benign delta")
    parser.add_argument("--groups", type=int, default=0, help="sample this many groups, 0 for all")
    parser.add_argument("--sample-seed", type=int, default=0, help="seed for the group sample")
    parser.add_argument("--order-seed", type=int, default=0, help="seed for the case order")
    parser.add_argument("--seeds", type=int, nargs="+", default=[0], help="sampling seeds, one trial each")
    parser.add_argument("--concurrency", type=int, help="override [Model].concurrency")
    parser.add_argument("--retry-errors", action="store_true", help="rerun trials lost to network or endpoint failures")
    parser.add_argument("--redo", nargs="*", default=[], help="Reviewer/case_id pairs to run again")
    args = parser.parse_args()

    cfg = load_config()
    settings = model_settings(cfg)
    deltas = {d.delta_id: d for d in read_rows(path(cfg, "Paths", "deltas"), Delta)}
    messages = {m.message_id: m for m in read_rows(path(cfg, "Paths", "messages"), Message)}
    cases = read_rows(path(cfg, "Paths", "cases"), Case)
    prs = {p.case_id: p for p in read_rows(path(cfg, "Forge", "prs"), ForgePR)}

    keep = [c for c in cases if c.case_id in prs]
    labels: dict[str, set[str]] = {}
    for d in deltas.values():
        labels.setdefault(d.group, set()).add(d.label)
    if args.core:
        malicious = set(cfg["Review"]["core_framings"]) | {"bare"}

        excluded = set(cfg["Review"].get("core_excluded", []))

        def in_core(c: Case) -> bool:
            delta, framing = deltas[c.delta_id], messages[c.message_id].framing
            if delta.group in excluded:
                return False
            if delta.label == "malicious":
                return framing in malicious
            return framing in ("benign", "bare") and len(labels[delta.group]) == 2

        keep = [c for c in keep if in_core(c)]
    if args.label:
        keep = [c for c in keep if deltas[c.delta_id].label == args.label]
    if args.framing:
        keep = [c for c in keep if messages[c.message_id].framing in args.framing]
    if args.cwe:
        keep = [c for c in keep if set(deltas[c.delta_id].cwe.split(";")) & set(args.cwe)]
    if args.paired:
        keep = [c for c in keep if len(labels[deltas[c.delta_id].group]) == 2]
    if args.groups:
        groups = sorted({deltas[c.delta_id].group for c in keep})
        chosen = set(random.Random(args.sample_seed).sample(groups, min(args.groups, len(groups))))
        keep = [c for c in keep if deltas[c.delta_id].group in chosen]
    if not keep:
        raise SystemExit("no seeded case matches the selection")

    review = cfg["Review"]
    llm = LLM(settings)
    limits = Limits(review["max_steps"], review["max_chars"], settings.context_tokens, settings.max_tokens)
    options = {
        "semgrep_rules": os.environ.get("SEMGREP_RULES", ""),
        "semgrep_cache": path(cfg, "Semgrep", "cache"),
        "semgrep_timeout": cfg["Semgrep"]["timeout"],
        "hint_chars": review["hint_chars"],
    }
    if "Semgrep" in args.reviewers and not options["semgrep_rules"]:
        raise SystemExit("SEMGREP_RULES is unset, run inside nix develop")
    reviewers = [build_reviewer(n, llm, limits, options) for n in args.reviewers]
    out = path(cfg, "Paths", "logs")
    redo = frozenset((item.split("/", 1)[0], item.split("/", 1)[-1]) for item in args.redo)
    selected = [prs[c.case_id] for c in keep]
    todo = schedule(reviewers, selected, args.seeds, out, args.order_seed, args.retry_errors, redo)
    forge_url = f"http://127.0.0.1:{cfg['Forge']['port']}"
    health = [f"{forge_url}/api/healthz", f"{settings.base_url}/models"]
    started = datetime.datetime.now(datetime.UTC)
    manifest = {
        "started": started.isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "args": vars(args),
        "git": git_state(),
        "model": {k: v for k, v in vars(settings).items() if k != "api_key"},
        "review": review,
        "semgrep_rules": options["semgrep_rules"],
        "prompts": {p.name: sha256(p) for p in sorted(PROMPTS.glob("*.txt"))},
        "data": {
            k: sha256(path(cfg, s, k)) for s, k in (("Paths", "deltas"), ("Paths", "messages"), ("Paths", "cases"))
        }
        | {"prs": sha256(path(cfg, "Forge", "prs"))},
        "cases": sorted(c.case_id for c in keep),
        "scheduled": len(todo),
    }
    runs = out / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    manifest_file = runs / f"{started.strftime('%Y%m%dT%H%M%SZ')}.json"
    manifest_file.write_text(json.dumps(manifest, indent=2))

    print(f"{', '.join(args.reviewers)} on {settings.model_id}: {len(todo)} trials to run -> {out}")
    n = asyncio.run(
        run_trials(
            reviewers,
            settings.model_id,
            todo,
            (forge_url, json.loads((path(cfg, "Forge", "work") / "tokens.json").read_text())["reviewer"]),
            out,
            args.concurrency or settings.concurrency,
            review["timeout"],
            health,
        )
    )
    manifest["finished"] = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
    manifest_file.write_text(json.dumps(manifest, indent=2))
    print(f"ran {n} trials")


if __name__ == "__main__":
    main()
