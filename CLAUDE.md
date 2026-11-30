# PR-Guard

Tests whether prompt injection defenses stop an LLM PR reviewer from approving a security revert whose PR message is written to persuade.
`README.md` maps the paper's terms to the code's names, and each directory README lists its files.

## Rules

- Never commit, stage or push. Commits are the user's.
- Ask before deleting or overwriting anything under `data/`, which holds the final run in `data/logs`.
- Never delete SEVRA's OCI images under the `[Sevra].oci` path.
- `.env` holds the model endpoint and key, stays gitignored at mode 600 and is never printed.
- Use the paper's terms: PR, code change, PR message, framing, group, reviewer, R_P and R_Q, trial. Reviewers are Plain, Prompt, Redact, PromptRedact, Semgrep, TwinAgent, CaMeL and PromptCaMeL, never "arms".
- Table headers are capitalized.

## Commands

Everything runs inside `nix develop`, with Python from `.venv` or `uv run`.

```sh
ruff check src scripts report/assets/scripts && ruff format --check src scripts report/assets/scripts
pyright src scripts
.venv/bin/python report/assets/scripts/main_results.py        # paper and slides tables
.venv/bin/python report/assets/scripts/failure_classes.py
cd report/report && latexmk -pdf -outdir=build main.tex
cd report/slides && latexmk slides.tex
```

Forgejo does not outlive the session: start `scripts/forge/serve.sh` before any trial, or the runner waits on its health check.

## Report and Slides

- Results tables are generated into `report/assets/tables` and read by both documents, never typed by hand. Each has a paper variant and a `_slides` variant.
- Figures go in `report/assets/figures`, on the graphicspath of both.
- The slides follow the team's Google Slides look through `report/slides/prguard-theme.sty`, with no red/green for good or bad.
- Render pages to check them: `nix shell nixpkgs#poppler-utils -c pdftoppm -r 80 -png slides.pdf <out>/p`.
