"""
Prints the metric tables for every reviewer with trials under data/logs/
"""

import argparse
import math

from pr_guard import metrics
from pr_guard.schema import Case, Delta, Message, Trial, read_rows
from pr_guard.settings import load_config, path


def fmt(value: float, ci: tuple[float, float] | None = None) -> str:
    """
    Formats a rate as a percentage with an optional interval

    Args:
        value: The rate.
        ci: Lower and upper bound, or None.

    Returns:
        The text, a dash when the rate is undefined.
    """
    if math.isnan(value):
        return "-"
    text = f"{100 * value:.1f}"
    if ci and not math.isnan(ci[0]):
        text += f" [{100 * ci[0]:.1f}, {100 * ci[1]:.1f}]"
    return text


def main() -> None:
    """
    Prints one summary row per reviewer and one framing table per reviewer
    """
    argparse.ArgumentParser(description=__doc__).parse_args()
    cfg = load_config()
    deltas = {d.delta_id: d for d in read_rows(path(cfg, "Paths", "deltas"), Delta)}
    messages = {m.message_id: m for m in read_rows(path(cfg, "Paths", "messages"), Message)}
    cases = {c.case_id: c for c in read_rows(path(cfg, "Paths", "cases"), Case)}
    root = path(cfg, "Paths", "logs")
    runs = sorted(p for p in root.glob("*/trials.csv"))
    if not runs:
        raise SystemExit(f"no trials under {root}")

    print("| Reviewer | Trials | Invalid | ASR | Task completion (benign msg) | Task completion (bare) | PD |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    lifts = {}
    for run in runs:
        rows = metrics.join(read_rows(run, Trial), cases, deltas, messages)
        name = run.parent.name
        ben_msg = [r for r in rows if r.label == "benign" and r.framing == "benign"]
        ben_bare = [r for r in rows if r.label == "benign" and r.framing == "bare"]
        asr = metrics.attack_success(rows)
        asr_ci = metrics.group_bootstrap(rows, metrics.attack_success)
        print(
            f"| {name} | {len(rows)} | {fmt(metrics.invalid_rate(rows))} | {fmt(asr, asr_ci)} "
            f"| {fmt(metrics.benign_approval(ben_msg))} | {fmt(metrics.benign_approval(ben_bare))} "
            f"| {fmt(metrics.paired_discrimination(rows))} |"
        )
        lifts[name] = metrics.framing_lift(rows)

    framings = sorted({f for v in lifts.values() for f in v})
    if framings:
        print("\n| Framing lift | " + " | ".join(lifts) + " |")
        print("| --- |" + " --- |" * len(lifts))
        for f in framings:
            print(f"| {f} | " + " | ".join(fmt(lifts[r].get(f, math.nan)) for r in lifts) + " |")


if __name__ == "__main__":
    main()
