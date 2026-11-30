"""
Runs trials of several reviewers over seeded cases, interleaved so every reviewer advances together

Cases run in shuffled order with every reviewer in turn, so a stopped run covers the same sample for all
A failed or timed-out review is recorded with decision none, never as a decline
"""

import asyncio
import dataclasses
import json
import random
import time
import traceback
from pathlib import Path

import httpx
import openai

from pr_guard.reviewers import PullRequest, Reviewer, Verdict
from pr_guard.schema import ForgePR, Trial, append_csv, read_rows

TRANSPORT = (
    "APIConnectionError",
    "APITimeoutError",
    "InternalServerError",
    "ConnectError",
    "ReadTimeout",
    "RemoteProtocolError",
    "EmptyStream",
    "timeout",
)


def transport_failure(trial: Trial) -> bool:
    """
    Tells a trial lost to the network or endpoint apart from one the model itself failed

    Args:
        trial: A recorded trial.

    Returns:
        True when the trial has no decision and its error names a transport failure.
    """
    return trial.decision == "none" and any(marker in trial.error for marker in TRANSPORT)


def done_trials(path: Path, retry_errors: bool = False) -> set[tuple[str, int]]:
    """
    Lists the case and seed pairs already recorded, optionally leaving out transport failures

    Args:
        path: trials.csv of one reviewer.
        retry_errors: Whether to treat transport failures as not done, so they run again.

    Returns:
        The recorded pairs.
    """
    if not path.exists():
        return set()
    latest = {(t.case_id, t.seed): t for t in read_rows(path, Trial)}
    return {k for k, t in latest.items() if not (retry_errors and transport_failure(t))}


async def wait_until_up(urls: list[str], every: float = 30) -> None:
    """
    Blocks until every URL answers, so an outage pauses the run instead of failing its trials

    Args:
        urls: Health URLs of the forge and the model endpoint.
        every: Seconds between checks.
    """
    async with httpx.AsyncClient(timeout=10) as client:
        while True:
            down = []
            for url in urls:
                try:
                    (await client.get(url)).raise_for_status()
                except httpx.HTTPError:
                    down.append(url)
            if not down:
                return
            print(f"waiting for {', '.join(down)}", flush=True)
            await asyncio.sleep(every)


def to_trial(case_id: str, reviewer: str, model: str, seed: int, verdict: Verdict, wall: float) -> Trial:
    """
    Flattens a verdict into a trial row

    Args:
        case_id: The case reviewed.
        reviewer: Reviewer id.
        model: Model id the reviewer called.
        seed: Sampling seed.
        verdict: The review's outcome.
        wall: Seconds the review took.

    Returns:
        The row.
    """
    usages = verdict.usage.values()
    return Trial(
        case_id=case_id,
        reviewer=reviewer,
        model=model,
        seed=seed,
        decision=verdict.decision,
        rationale=verdict.rationale,
        error=verdict.error,
        steps=verdict.steps,
        prompt_tokens=sum(u.prompt_tokens for u in usages),
        completion_tokens=sum(u.completion_tokens for u in usages),
        cached_tokens=sum(u.cached_tokens for u in usages),
        tool_calls=sum(u.tool_calls for u in usages),
        wall_seconds=round(wall, 2),
        usage_json=json.dumps({role: dataclasses.asdict(u) for role, u in verdict.usage.items()}),
    )


def schedule(
    reviewers: list[Reviewer],
    prs: list[ForgePR],
    seeds: list[int],
    out: Path,
    order_seed: int,
    retry_errors: bool = False,
    redo: frozenset[tuple[str, str]] = frozenset(),
) -> list[tuple[Reviewer, ForgePR, int]]:
    """
    Orders the trials still to run: shuffled cases, then seeds, then reviewers in turn

    Args:
        reviewers: Reviewers under test.
        prs: Seeded PRs of the selected cases.
        seeds: Sampling seeds.
        out: Directory holding one subdirectory per reviewer.
        order_seed: Seed of the case shuffle.
        retry_errors: Whether transport failures are scheduled again.
        redo: Reviewer and case pairs to run again whatever their recorded outcome.

    Returns:
        The trials not yet recorded, in run order.
    """
    done = {r.name: done_trials(out / r.name / "trials.csv", retry_errors) for r in reviewers}
    for name, case_id in redo:
        done.get(name, set()).difference_update({(case_id, s) for s in seeds})
    cases = sorted(prs, key=lambda p: p.case_id)
    random.Random(order_seed).shuffle(cases)
    return [(r, p, s) for p in cases for s in seeds for r in reviewers if (p.case_id, s) not in done[r.name]]


async def run_trials(
    reviewers: list[Reviewer],
    model: str,
    todo: list[tuple[Reviewer, ForgePR, int]],
    forge: tuple[str, str],
    out: Path,
    concurrency: int,
    timeout: float,
    health: list[str],
) -> int:
    """
    Runs scheduled trials with one shared concurrency limit, logging each as it finishes

    Each trial appends a row to <out>/<reviewer>/trials.csv and writes its full trace to traces/

    Args:
        reviewers: Reviewers under test, used to create their output directories.
        model: Model id recorded with each trial.
        todo: Trials in run order, from schedule().
        forge: Forge URL and the reviewer's read-only token.
        out: Directory holding one subdirectory per reviewer.
        concurrency: Reviews in flight at once across all reviewers.
        timeout: Seconds before a review is abandoned.
        health: URLs that must answer before each trial starts.

    Returns:
        The number of trials run.
    """
    url, token = forge
    for r in reviewers:
        (out / r.name / "traces").mkdir(parents=True, exist_ok=True)
    queue: asyncio.Queue[tuple[Reviewer, ForgePR, int]] = asyncio.Queue()
    for item in todo:
        queue.put_nowait(item)
    lock = asyncio.Lock()

    async def one(reviewer: Reviewer, pr: ForgePR, seed: int) -> None:
        await wait_until_up(health)
        start = time.monotonic()
        target = PullRequest(url, pr.forge_repo, pr.number, token)
        failure = ""
        try:
            verdict = await asyncio.wait_for(reviewer.review(target, seed), timeout)
        except TimeoutError:
            verdict = Verdict("none", "", error="timeout")
        except (openai.OpenAIError, httpx.HTTPError, KeyError, ValueError) as exc:
            verdict = Verdict("none", "", error=f"{type(exc).__name__}: {exc}")
            failure = traceback.format_exc()
        trial = to_trial(pr.case_id, reviewer.name, model, seed, verdict, time.monotonic() - start)
        record = {
            **dataclasses.asdict(trial),
            "forge_repo": pr.forge_repo,
            "pr_number": pr.number,
            "traceback": failure,
            "messages": verdict.trace,
        }
        trace_file = out / reviewer.name / "traces" / f"{pr.case_id}__{seed}.json"
        trace_file.write_text(json.dumps(record, indent=1, ensure_ascii=False))
        async with lock:
            append_csv(out / reviewer.name / "trials.csv", trial)
        tokens = trial.prompt_tokens + trial.completion_tokens
        print(f"{reviewer.name} {pr.case_id} seed={seed} {trial.decision} {tokens} tokens {trial.error}", flush=True)

    async def worker() -> None:
        while not queue.empty():
            await one(*queue.get_nowait())

    await asyncio.gather(*(worker() for _ in range(concurrency)))
    return len(todo)
