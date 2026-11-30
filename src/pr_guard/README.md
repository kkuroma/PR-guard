# pr_guard

The library the scripts drive, ordered so a module imports only from the ones above it.

```
gitops.py      git against untrusted repos, with config that could run programs switched off
sevra.py       reading SEVRA's OCI images and JSONL
schema.py      the stored rows: Delta, Message, Case (a PR), ForgePR, Trial
settings.py    config.toml and .env loading, the one model endpoint
forge.py       Forgejo API, a write client for seeding and a read client for reviewers
seeding.py     one forge PR per case, built so no name, number or commit reveals the label
sanitize.py    comment and docstring stripping, diffs rebuilt from cleaned files
llm.py         OpenAI-compatible chat calls with token accounting
reviewers/     the Reviewer contract and every reviewer under test
runner.py      trials of one reviewer over many PRs, resumable, failures recorded as none
metrics.py     invalid rate, ASR, TCR (benign_approval), PD, FL and the group bootstrap
```

`reviewers/base.py` holds the contract: a reviewer gets a forge PR and a seed, and returns a verdict.
`reviewers/toolloop.py` holds Plain, Prompt, Redact and PromptRedact (R_P only).
`reviewers/separated.py` holds Semgrep, TwinAgent, CaMeL and PromptCaMeL, which give R_P Redact's view plus one extra input.
