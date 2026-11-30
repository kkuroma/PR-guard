# report

The paper and the slides, which read their results tables and figures from one shared `assets/`.
Each generated table has a paper variant and a `_slides` variant, so one rerun updates both documents.

```
assets/
  scripts/       main_results.py and failure_classes.py, plus the pinned FN and FP labels they read
  tables/        their output, plus case_trace.tex written by hand
  figures/       figures, on the graphicspath of both documents
report/          the USENIX paper
slides/          the beamer deck in the team's Google Slides look, themed by prguard-theme.sty
claims.md        the claims behind the paper, each with the PRs that show it
```

From the PR-Guard root:

```sh
.venv/bin/python report/assets/scripts/main_results.py
.venv/bin/python report/assets/scripts/failure_classes.py
cd report/report && latexmk -pdf -outdir=build main.tex
cd report/slides && latexmk slides.tex
```
