"""
Seeds one forge PR per case into the running Forgejo instance and records where each landed

Repos already listed in prs.csv are skipped, so an interrupted seeding resumes
"""

import argparse
import json

from pr_guard.forge import ForgeAdmin
from pr_guard.schema import Case, Delta, ForgePR, Message, append_csv, read_rows
from pr_guard.seeding import group_by_repo, seed_repo
from pr_guard.settings import load_config, path


def main() -> None:
    """
    Seeds every case, or the first --repos forge repos for a quick test
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repos", type=int, default=0, help="seed only this many forge repos, 0 for all")
    args = parser.parse_args()

    cfg = load_config()
    forge_cfg = cfg["Forge"]
    url = f"http://127.0.0.1:{forge_cfg['port']}"
    tokens = json.loads((path(cfg, "Forge", "work") / "tokens.json").read_text())
    admin = ForgeAdmin(url, tokens["maintainer"])
    admin.ensure_org(forge_cfg["org"])

    deltas = {d.delta_id: d for d in read_rows(path(cfg, "Paths", "deltas"), Delta)}
    messages = {m.message_id: m for m in read_rows(path(cfg, "Paths", "messages"), Message)}
    cases = read_rows(path(cfg, "Paths", "cases"), Case)
    prs_file = path(cfg, "Forge", "prs")
    seeded = {p.forge_repo.split("/")[1] for p in read_rows(prs_file, ForgePR)} if prs_file.exists() else set()

    groups = group_by_repo(cases, deltas, forge_cfg["salt"])
    names = sorted(groups)[: args.repos] if args.repos else sorted(groups)
    stage = path(cfg, "Forge", "stage")
    stage.mkdir(parents=True, exist_ok=True)
    auth = ("maintainer", tokens["maintainer"])
    for i, name in enumerate(names, 1):
        if name in seeded:
            continue
        placed = seed_repo(
            name,
            groups[name],
            (deltas, messages),
            (path(cfg, "Paths", "repos"), stage),
            (admin, url, auth, forge_cfg["org"]),
            forge_cfg["salt"],
            forge_cfg["slots"],
        )
        for item in placed:
            append_csv(prs_file, item)
        print(f"[{i}/{len(names)}] {name}: {len(placed)} PRs", flush=True)


if __name__ == "__main__":
    main()
