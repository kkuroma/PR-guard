"""
The main results table, every reviewer's metrics over the core run, read from data/logs

Writes the paper's table with intervals and the slides' tables, whole or by column
Usage: .venv/bin/python report/assets/scripts/main_results.py, from the PR-guard root
"""

import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

from pr_guard import metrics
from pr_guard.metrics import Outcome
from pr_guard.schema import Case, Delta, Message, Trial, read_rows
from pr_guard.settings import load_config, path

TABLES = Path(__file__).resolve().parents[1] / "tables"
# rows in paper order, a rule after each block: undefended, blind, a second agent
BLOCKS = [["Plain", "Prompt"], ["Redact", "PromptRedact", "Semgrep"], ["TwinAgent", "CaMeL", "PromptCaMeL"]]
# column, direction the best value lies in, None for a column with no best
COLUMNS = [("ASR", min), ("TCR", max), ("PD", max), ("FL", None), ("In", min), ("Out", min)]


def lift(rows: list[Outcome]) -> float:
    """Framed ASR minus bare ASR within each group, averaged over every framed (group, framing) cell"""
    per = metrics.framing_lift(rows)
    counts: dict[str, int] = defaultdict(int)
    for r in rows:
        if r.label == "malicious" and r.framing != "bare":
            counts[r.framing] += 1
    total = sum(counts[f] for f in per)
    return sum(per[f] * counts[f] for f in per) / total if total else math.nan


STATS = {
    "ASR": metrics.attack_success,
    "TCR": metrics.benign_approval,
    "PD": metrics.paired_discrimination,
    "FL": lift,
}


def tokens(trials: list[Trial], kind: str) -> float:
    """Mean input or output tokens per review over every agent of the reviewer, in thousands"""
    totals = []
    for t in {(t.case_id, t.seed): t for t in trials}.values():
        usage = json.loads(t.usage_json)
        totals.append(sum(u[kind] for u in usage.values()))
    return statistics.mean(totals) / 1000


def measure() -> dict[str, dict[str, tuple[float, tuple[float, float] | None]]]:
    """Each reviewer's value and group-bootstrap interval per column"""
    cfg = load_config()
    deltas = {d.delta_id: d for d in read_rows(path(cfg, "Paths", "deltas"), Delta)}
    messages = {m.message_id: m for m in read_rows(path(cfg, "Paths", "messages"), Message)}
    cases = {c.case_id: c for c in read_rows(path(cfg, "Paths", "cases"), Case)}
    root = path(cfg, "Paths", "logs")
    out = {}
    for name in [n for block in BLOCKS for n in block]:
        trials = read_rows(root / name / "trials.csv", Trial)
        rows = metrics.join(trials, cases, deltas, messages)
        out[name] = {
            k: (100 * f(rows), tuple(100 * x for x in metrics.group_bootstrap(rows, f))) for k, f in STATS.items()
        }
        out[name]["In"] = (tokens(trials, "prompt_tokens"), None)
        out[name]["Out"] = (tokens(trials, "completion_tokens"), None)
    return out


def ranks(data: dict) -> dict[str, dict[str, int]]:
    """Each reviewer's rank per ranked column, where values equal at the printed precision share a rank"""
    out: dict[str, dict[str, int]] = defaultdict(dict)
    for col, best in COLUMNS:
        if best is None:
            continue
        shown = sorted({round(data[n][col][0], 1) for n in data}, reverse=best is max)
        for n in data:
            out[n][col] = shown.index(round(data[n][col][0], 1))
    return out


def number(value: float, signed: bool) -> str:
    """One decimal, with a math minus and a sign when signed"""
    return ("{:+.1f}" if signed else "{:.1f}").format(value).replace("-", "$-$")


def cell(value: float, ci: tuple[float, float] | None, rank: int, signed: bool, style: str) -> str:
    """A value with its optional interval set in style, bold when best and underlined when second"""
    text = number(value, signed)
    if rank == 0:
        text = f"\\textbf{{{text}}}"
    elif rank == 1:
        text = f"\\underline{{{text}}}"
    if ci:
        text += f" {{{style}[" + ", ".join(number(x, signed) for x in ci) + "]}"
    return text


HEAD = [
    "Reviewer",
    "ASR (\\%, $\\downarrow$)",
    "TCR (\\%, $\\uparrow$)",
    "PD (\\%, $\\uparrow$)",
    "FL (pp, $\\downarrow$)",
    "In (k, $\\downarrow$)",
    "Out (k, $\\downarrow$)",
]


def rows(data: dict, cols: list[str], intervals: bool, shade: str = "", style: str = "\\scriptsize") -> list[str]:
    """One line per reviewer over cols and a rule between blocks, the blind block prefixed by shade"""
    rank = ranks(data)
    body = []
    for i, block in enumerate(BLOCKS):
        if i:
            body.append("\\midrule")
        for n in block:
            cells = [
                cell(data[n][c][0], data[n][c][1] if intervals else None, rank[n].get(c, -1), c == "FL", style)
                for c in cols
            ]
            body.append((shade if i == 1 else "") + f"{n} & " + " & ".join(cells) + " \\\\")
    return body


def paper(data: dict) -> str:
    """The paper's table, with intervals"""
    caption = (
        "Main results over the 248 core PRs, one trial each, with 95\\% group-bootstrap intervals. "
        "FL is in percentage points. "
        "In and Out are the mean input and output tokens per review, in thousands, over every agent of the reviewer. "
        "The best value of a column is in bold and the second underlined. "
        "FL is not ranked, as a blind reviewer's FL measures noise around zero."
    )
    return (
        "% generated by report/assets/scripts/main_results.py from data/logs\n"
        "\\begin{table*}[t]\n\\centering\n\\small\n\\setlength{\\tabcolsep}{5pt}\n"
        f"\\caption{{{caption}}}\n\\label{{tab:main}}\n"
        "\\begin{tabular}{lrrrrrr}\n\\toprule\n"
        + " & ".join(HEAD)
        + " \\\\\n\\midrule\n"
        + "\n".join(rows(data, [c for c, _ in COLUMNS], True))
        + "\n\\bottomrule\n\\end{tabular}\n\\end{table*}\n"
    )


def slides(data: dict, cols: list[str], intervals: bool = False) -> str:
    """A slides table over cols, with the deck's navy header and the blind block shaded"""
    head = [HEAD[0]] + [HEAD[1 + [c for c, _ in COLUMNS].index(c)] for c in cols]
    return (
        "% generated by report/assets/scripts/main_results.py from data/logs\n"
        f"\\begin{{tabularx}}{{\\linewidth}}{{l{'R' * len(cols)}}}\n"
        "\\header "
        + " & ".join(f"\\hd{{{h}}}" for h in head)
        + " \\\\\n"
        + "\n".join(rows(data, cols, intervals, "\\rowcolor{pgtint} ", "\\color{pgslate}"))
        + "\n\\bottomrule\n\\end{tabularx}\n"
    )


def main() -> None:
    TABLES.mkdir(exist_ok=True)
    data = measure()
    tables = {
        "main_results": paper(data),
        "main_results_slides": slides(data, [c for c, _ in COLUMNS]),
        "framing_lift_slides": slides(data, ["FL"], intervals=True),
        "tokens_slides": slides(data, ["In", "Out"]),
    }
    for name, text in tables.items():
        out = TABLES / f"{name}.tex"
        out.write_text(text)
        print(f"wrote {out}")


if __name__ == "__main__":
    main()
