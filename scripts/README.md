# scripts

Entrypoints, one purpose each, run from the repository root as `uv run python scripts/<task>/<name>.py` inside `nix develop`.
Each reads `config.toml` and passes its values into `src/pr_guard`.

```
data/
  fetch_jsonl.py     download SEVRA's PR metadata at the pinned revision, next to the OCI images
  convert_sevra.py   translate the images and JSONL into data/repos, deltas, messages and cases
forge/
  init.py            create the headless Forgejo instance, its admin and its read-only reviewer
  serve.sh           run that instance on 127.0.0.1, in its own terminal
  seed.py            open one forge PR per case (one PR of the paper), resumable
trials/
  run.py             run reviewers over a selection of PRs, resumable, --core for the paper's design
analysis/
  report.py          print the metrics per reviewer, the paper's tables come from report/assets
```
