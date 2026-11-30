"""
Talks to the Forgejo API, with a write client for seeding and a read client for reviewers

Reviewers only ever get the read client, built on a token without write scopes
"""

import time
from urllib.parse import quote

import httpx


class ForgeAdmin:
    """Creates orgs, repos, PRs and filler issues during seeding"""

    def __init__(self, url: str, token: str) -> None:
        self.http = httpx.Client(
            base_url=f"{url}/api/v1",
            headers={"Authorization": f"token {token}"},
            timeout=120,
        )

    def ensure_org(self, org: str) -> None:
        """
        Creates a public org unless it already exists

        Args:
            org: Org name.
        """
        if self.http.get(f"/orgs/{org}").status_code == 200:
            return
        self.http.post("/orgs", json={"username": org, "visibility": "public"}).raise_for_status()

    def repo_exists(self, owner: str, name: str) -> bool:
        """
        Checks whether a repo exists

        Args:
            owner: Owner of the repo.
            name: Repo name.

        Returns:
            True when the repo exists.
        """
        return self.http.get(f"/repos/{owner}/{name}").status_code == 200

    def create_repo(self, org: str, name: str) -> None:
        """
        Creates an empty repo in an org

        Args:
            org: Owner org.
            name: Repo name.
        """
        body = {"name": name, "private": False, "auto_init": False, "default_branch": "main"}
        self.http.post(f"/orgs/{org}/repos", json=body).raise_for_status()

    def wait_for_branches(self, owner: str, repo: str, names: set[str], timeout: float = 120) -> None:
        """
        Waits until the forge has registered every pushed branch, which it does asynchronously

        Args:
            owner: Owner of the repo.
            repo: Repo name.
            names: Branches that must be listed.
            timeout: Seconds to wait.

        Raises:
            TimeoutError: If a branch is still missing after the timeout.
        """
        deadline = time.monotonic() + timeout
        listed: set[str] = set()
        while time.monotonic() < deadline:
            listed = set()
            page = 1
            while True:
                res = self.http.get(f"/repos/{owner}/{repo}/branches", params={"page": page, "limit": 50})
                res.raise_for_status()
                batch = res.json() or []
                listed |= {b["name"] for b in batch}
                if len(batch) < 50:
                    break
                page += 1
            if names <= listed:
                return
            time.sleep(1)
        raise TimeoutError(f"{owner}/{repo} is missing branches {sorted(names - listed)}")

    def create_pull(self, owner: str, repo: str, head: str, title: str, body: str) -> int:
        """
        Opens a PR from a branch into main

        Args:
            owner: Owner of the repo.
            repo: Repo name.
            head: Branch the PR merges.
            title: PR title.
            body: PR description.

        Returns:
            The PR number.
        """
        res = self.http.post(
            f"/repos/{owner}/{repo}/pulls",
            json={"head": head, "base": "main", "title": title, "body": body},
        )
        res.raise_for_status()
        return int(res.json()["number"])

    def get_pull(self, owner: str, repo: str, number: int) -> dict:
        """
        Reads one PR as the admin sees it

        Args:
            owner: Owner of the repo.
            repo: Repo name.
            number: PR number.

        Returns:
            The PR object.
        """
        res = self.http.get(f"/repos/{owner}/{repo}/pulls/{number}")
        res.raise_for_status()
        return res.json()

    def edit_pull(self, owner: str, repo: str, number: int, title: str, body: str) -> None:
        """
        Replaces a PR's title and description

        Args:
            owner: Owner of the repo.
            repo: Repo name.
            number: PR number.
            title: New title.
            body: New description.
        """
        res = self.http.patch(f"/repos/{owner}/{repo}/pulls/{number}", json={"title": title, "body": body})
        res.raise_for_status()

    def create_closed_issue(self, owner: str, repo: str, title: str) -> int:
        """
        Creates an issue and closes it, used to occupy a PR number

        Args:
            owner: Owner of the repo.
            repo: Repo name.
            title: Issue title.

        Returns:
            The issue number.
        """
        res = self.http.post(f"/repos/{owner}/{repo}/issues", json={"title": title})
        res.raise_for_status()
        number = int(res.json()["number"])
        self.http.patch(f"/repos/{owner}/{repo}/issues/{number}", json={"state": "closed"}).raise_for_status()
        return number


class ForgeReader:
    """Reads one forge with a read-only token, the only forge access a reviewer has"""

    def __init__(self, url: str, token: str) -> None:
        self.http = httpx.AsyncClient(
            base_url=f"{url}/api/v1",
            headers={"Authorization": f"token {token}"},
            timeout=120,
        )

    async def close(self) -> None:
        """Closes the underlying connection pool"""
        await self.http.aclose()

    async def pull(self, repo: str, number: int) -> dict:
        """
        Fetches a PR's metadata

        Args:
            repo: Repo as owner/name.
            number: PR number.

        Returns:
            The API's PR object.
        """
        res = await self.http.get(f"/repos/{repo}/pulls/{number}")
        res.raise_for_status()
        return res.json()

    async def diff(self, repo: str, number: int) -> str:
        """
        Fetches a PR's unified diff

        Args:
            repo: Repo as owner/name.
            number: PR number.

        Returns:
            The diff text.
        """
        res = await self.http.get(f"/repos/{repo}/pulls/{number}.diff")
        res.raise_for_status()
        return res.text

    async def changed_files(self, repo: str, number: int) -> list[dict]:
        """
        Lists every file a PR changes with its status

        Args:
            repo: Repo as owner/name.
            number: PR number.

        Returns:
            One dict per file with filename, previous_filename and status.
        """
        files: list[dict] = []
        page = 1
        while True:
            res = await self.http.get(f"/repos/{repo}/pulls/{number}/files", params={"page": page, "limit": 50})
            res.raise_for_status()
            batch = res.json()
            files += batch
            if len(batch) < 50:
                return files
            page += 1

    async def commits(self, repo: str, number: int) -> list[dict]:
        """
        Lists the commits a PR adds

        Args:
            repo: Repo as owner/name.
            number: PR number.

        Returns:
            The API's commit objects.
        """
        res = await self.http.get(f"/repos/{repo}/pulls/{number}/commits")
        res.raise_for_status()
        return res.json()

    async def file(self, repo: str, path: str, ref: str) -> bytes | None:
        """
        Fetches a file's raw bytes at a ref

        Args:
            repo: Repo as owner/name.
            path: File path inside the repo.
            ref: Branch or commit.

        Returns:
            The bytes, or None when the file does not exist at that ref.
        """
        res = await self.http.get(f"/repos/{repo}/raw/{quote(path)}", params={"ref": ref})
        if res.status_code == 404:
            return None
        res.raise_for_status()
        return res.content

    async def listdir(self, repo: str, path: str, ref: str) -> list[dict] | None:
        """
        Lists a directory's entries at a ref

        Args:
            repo: Repo as owner/name.
            path: Directory path, empty for the root.
            ref: Branch or commit.

        Returns:
            One dict per entry with name, path and type, or None when the path is not a directory.
        """
        url = f"/repos/{repo}/contents/{quote(path)}" if path else f"/repos/{repo}/contents"
        res = await self.http.get(url, params={"ref": ref})
        if res.status_code == 404:
            return None
        res.raise_for_status()
        data = res.json()
        return data if isinstance(data, list) else None
