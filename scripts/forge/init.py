"""
Creates a headless Forgejo instance under [Forge].work with an admin and a read-only reviewer

Writes app.ini, the database and tokens.json, and refuses to run when app.ini already exists
The admin token seeds PRs, the reviewer token can only read, so a reviewer cannot change the forge
"""

import json
import secrets
import subprocess
from pathlib import Path

from pr_guard.settings import load_config, path

ADMIN = "maintainer"
REVIEWER = "reviewer"
ADMIN_SCOPES = "write:repository,write:organization,write:issue,write:user"
REVIEWER_SCOPES = "read:repository,read:issue"


def forgejo(ini: Path, work: Path, *args: str) -> str:
    """
    Runs one Forgejo CLI command against this instance

    Args:
        ini: Path to app.ini.
        work: Forgejo work path.
        args: Subcommand and its arguments.

    Returns:
        Stripped stdout.
    """
    cmd = ["forgejo", *args, "--config", str(ini), "--work-path", str(work)]
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()


def app_ini(work: Path, port: int) -> str:
    """
    Writes the instance config: localhost only, no registration, no SSH, no outbound calls

    Args:
        work: Forgejo work path.
        port: HTTP port on 127.0.0.1.

    Returns:
        The app.ini text.
    """
    secret = subprocess.run(["forgejo", "generate", "secret", "SECRET_KEY"], capture_output=True, text=True, check=True)
    internal = subprocess.run(
        ["forgejo", "generate", "secret", "INTERNAL_TOKEN"], capture_output=True, text=True, check=True
    )
    return f"""APP_NAME = forge
RUN_MODE = prod
WORK_PATH = {work}

[server]
PROTOCOL = http
HTTP_ADDR = 127.0.0.1
HTTP_PORT = {port}
ROOT_URL = http://127.0.0.1:{port}/
DISABLE_SSH = true
START_SSH_SERVER = false
OFFLINE_MODE = true
LFS_START_SERVER = false
APP_DATA_PATH = {work}/appdata

[database]
DB_TYPE = sqlite3
PATH = {work}/forgejo.db
SQLITE_JOURNAL_MODE = WAL

[repository]
ROOT = {work}/repositories
DEFAULT_BRANCH = main

[security]
INSTALL_LOCK = true
SECRET_KEY = {secret.stdout.strip()}
INTERNAL_TOKEN = {internal.stdout.strip()}

[service]
DISABLE_REGISTRATION = true
REQUIRE_SIGNIN_VIEW = true

[oauth2]
ENABLED = false

[mailer]
ENABLED = false

[picture]
DISABLE_GRAVATAR = true

[indexer]
REPO_INDEXER_ENABLED = false

[cron]
ENABLED = false

[actions]
ENABLED = false

[session]
PROVIDER = memory

[log]
LEVEL = Warn
ROOT_PATH = {work}/log
"""


def main() -> None:
    """
    Initializes the instance and writes the two tokens to tokens.json
    """
    cfg = load_config()
    work = path(cfg, "Forge", "work")
    ini = work / "custom" / "conf" / "app.ini"
    if ini.exists():
        raise SystemExit(f"{ini} already exists, the instance is initialized")
    ini.parent.mkdir(parents=True, exist_ok=True)
    ini.write_text(app_ini(work, cfg["Forge"]["port"]))
    forgejo(ini, work, "migrate")
    tokens = {}
    for user, scopes, admin in ((ADMIN, ADMIN_SCOPES, True), (REVIEWER, REVIEWER_SCOPES, False)):
        create = ["admin", "user", "create", "--username", user, "--password", secrets.token_urlsafe(24)]
        create += ["--email", f"{user}@users.noreply.local", "--must-change-password=false"]
        forgejo(ini, work, *create, *(["--admin"] if admin else []))
        token = forgejo(
            ini,
            work,
            "admin",
            "user",
            "generate-access-token",
            "--username",
            user,
            "--token-name",
            f"{user}-token",
            "--scopes",
            scopes,
            "--raw",
        )
        tokens[user] = token
    out = work / "tokens.json"
    out.write_text(json.dumps(tokens, indent=2) + "\n")
    out.chmod(0o600)
    print(f"initialized {work}, start it with scripts/forge/serve.sh")


if __name__ == "__main__":
    main()
