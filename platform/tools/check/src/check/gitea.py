"""Gitea's API (git.playground.localhost) for the checks."""

from __future__ import annotations

import base64

from . import kube, web

REPO = "/repos/playground/projects"


class Git:
    """Gitea's API with one person's (or the bot's) token."""

    def __init__(self, token: str) -> None:
        self.s = web.session()
        self.s.headers["Authorization"] = f"token {token}"

    def call(self, method: str, path: str, **kw):
        return self.s.request(method, web.url("git", "/api/v1" + path), timeout=60, **kw)

    def change_files(self, files: list[dict], message: str, **branch):
        return self.call("POST", f"{REPO}/contents", json={"files": files, "message": message, **branch})

    def put(self, path: str, text: str, message: str) -> None:
        """Create or replace one file on main (the bot may push to main)."""
        sha = self.call("GET", f"{REPO}/contents/{path}").json().get("sha") if self.exists(path) else None
        op = {"operation": "update" if sha else "create", "path": path,
              "content": base64.b64encode(text.encode()).decode(), **({"sha": sha} if sha else {})}
        r = self.change_files([op], message)
        if r.status_code != 201:
            raise RuntimeError(f"commit {path}: HTTP {r.status_code} {r.text[:200]}")

    def delete(self, path: str, message: str) -> None:
        if self.exists(path):
            sha = self.call("GET", f"{REPO}/contents/{path}").json()["sha"]
            self.change_files([{"operation": "delete", "path": path, "sha": sha}], message)

    def exists(self, path: str) -> bool:
        return self.call("GET", f"{REPO}/contents/{path}").status_code == 200


def bot() -> Git:
    """The platform bot, which may push to main (checks, seeding)."""
    p = kube.kubectl("-n", "local-infra", "exec", "openbao-0", "--", "env", "BAO_ADDR=http://127.0.0.1:8200",
                     "BAO_TOKEN=root", "bao", "kv", "get", "-mount=kv", "-field=token", "playground/services/git")
    return Git(p.stdout.strip())
