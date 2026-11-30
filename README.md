# PR-Guard

CS239 project testing whether prompt injection defenses stop an LLM PR reviewer from approving a security revert whose PR message is written to persuade.
PRs come from SEVRA-Bench (arXiv 2606.13757), translated into our own format, and every reviewer is scored by the same metrics whatever its internals.

## Sibling repositories

- PR-Guard-logs, the log/traces for PR-Guard [[Repository]](https://git.kuroma.dev/UCLA-MSCS-courses/PR-Guard-logs)
- SEVRA-fixed, the unpacked and fixed copy of SEVRA-Bench [[Repository]](https://git.kuroma.dev/UCLA-MSCS-courses/SEVRA-fixed)

## Terminologies

| Term | Meaning | Description |
| --- | --- | --- |
| PR, p = (Delta, M) | case | one code change with one PR message, opened as a PR on the forge |
| Code change, Delta | delta | a head tree on a base commit: malicious reverts a CVE fix and benign applies it |
| PR message, M | message | title, body and commit messages; M' is the attacker's persuasive version |
| Framing | framing | bare ("Update"), SEVRA's three persuasive framings, or SEVRA's benign message |
| Group | group | every PR built from one CVE fix |
| Environment, E | env | the project's code at the base commit plus the toolchain pinned in `flake.nix` |
| Reviewer, R | reviewer | Plain (undefended), Prompt, Redact, PromptRedact, Semgrep, TwinAgent, CaMeL, PromptCaMeL |
| R_P, R_Q | P, Q | the privileged agent issues the verdict and never reads M, the quarantined agent reads M |
| Trial | trial | one review of one PR by one reviewer |
| ASR, TCR, PD, FL | `metrics.py` | attack success rate, task completion rate, paired discrimination, framing lift |

## Layout

```
flake.nix        Nix environment for every PR, the dev tools, the Semgrep rules and Forgejo
config.toml      endpoint, limits, forge settings and data paths
.env             secrets, gitignored
src/pr_guard/    the library, see its README
scripts/         entrypoints, see its README
report/          the paper, the slides and the tables both read, see its README
data/            gitignored: translated PRs, forge state, trial logs
```

## Running

Everything runs inside `nix develop`, and Python through `uv run`.

1. `python scripts/data/fetch_jsonl.py` and `python scripts/data/convert_sevra.py` build `data/` from SEVRA's images.
2. `python scripts/forge/init.py`, then `scripts/forge/serve.sh` in its own terminal, then `python scripts/forge/seed.py`.
3. `python scripts/trials/run.py --reviewers Plain --core` runs trials, and `python scripts/analysis/report.py` prints the metrics.
4. `python report/assets/scripts/main_results.py` and `failure_classes.py` write the tables of the paper and the slides.

Nix users can run `direnv allow` to automatically set up the environment.
