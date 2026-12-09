"""Deliver work from ~/projects as a pull request in one call.

    from playground_helpers import update_projects, deliver
    update_projects()                                   # before starting: main, up to date
    ...                                                 # write and check() the files
    deliver(["widgets/outlet_hours.py", "catalog/warehouse.md"],
            "Outlet hours widget", "Shows ... for a location id. Checked with check(...).")

deliver() makes a branch <you>/<topic> from where the clone is, commits only
the paths given (relative to ~/projects), pushes, and opens the pull request in
Gitea with your own token. It returns the pull request's link. Nothing reaches
main until someone merges it.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import requests

from . import _bao, _config

PROJECTS = Path("~/projects")
GITEA_API = "http://gitea.vetinari.svc:3000/api/v1/repos/playground/projects"
GITEA_PUBLIC = f"https://git.{_config.domain()}/playground/projects"


@dataclass
class Delivered:
    number: int
    url: str
    branch: str
    files: list[str]

    def __repr__(self) -> str:
        return f"pull request #{self.number} ({self.branch}, {len(self.files)} files): {self.url}"


def _git(*args: str, check: bool = True) -> str:
    p = subprocess.run(["git", "-C", str(PROJECTS.expanduser()), *args], capture_output=True, text=True,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if check and p.returncode != 0:
        raise _bao.PlaygroundError(f"git {' '.join(args)}: {(p.stderr or p.stdout).strip()[-400:]}")
    return p.stdout.strip()


def _notebook_user() -> str:
    if _bao.mode() != "notebook":
        raise _bao.PlaygroundError("deliver() and update_projects() work on your clone in a notebook")
    return _bao.identity().name


def update_projects() -> str:
    """Put ~/projects on an up-to-date main before starting new work (refuses if files were changed and not
    committed: deliver or stash them first)."""
    _notebook_user()
    dirty = [l for l in _git("status", "--porcelain").splitlines() if not l.startswith("??")]
    if dirty:
        raise _bao.PlaygroundError("~/projects has uncommitted changes to tracked files: "
                                   + ", ".join(l[3:] for l in dirty[:5]) + " (deliver them, or `git stash`)")
    _git("switch", "-q", "main")
    _git("pull", "-q", "--ff-only")
    return f"~/projects: main at {_git('log', '--oneline', '-1')}"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "change"


def deliver(paths: list[str], title: str, body: str = "", *, branch: str | None = None) -> Delivered:
    """Commit `paths` (relative to ~/projects) on a new branch, push it, and open a pull request; see the
    module docstring."""
    user = _notebook_user()
    if isinstance(paths, str):
        paths = [paths]
    root = PROJECTS.expanduser()
    missing = [p for p in paths if not (root / p).exists() and not _git("ls-files", p)]
    if missing:
        raise _bao.PlaygroundError(f"not in ~/projects: {', '.join(missing)}")
    branch = branch or f"{user}/{_slug(title)}"
    current = _git("branch", "--show-current")
    if current != branch:
        _git("switch", "-q", "-c", branch)
    _git("add", "--", *paths)
    if not _git("diff", "--cached", "--name-only"):
        raise _bao.PlaygroundError("nothing to commit: those files match the last commit")
    _git("commit", "-q", "-m", title + ("\n\n" + body if body else ""))
    _git("push", "-q", "-u", "origin", "HEAD")
    token = _bao.read(f"kv/data/playground/git/{user}")["data"]["data"]["token"]
    head = {"Authorization": f"token {token}"}
    existing = requests.get(f"{GITEA_API}/pulls", params={"state": "open", "limit": 50}, headers=head, timeout=30)
    pr = next((p for p in existing.json() if p.get("head", {}).get("ref") == branch), None) \
        if existing.status_code == 200 else None
    if pr is None:
        r = requests.post(f"{GITEA_API}/pulls", json={"head": branch, "base": "main", "title": title, "body": body},
                          headers=head, timeout=30)
        if r.status_code != 201:
            raise _bao.PlaygroundError(f"opening the pull request: HTTP {r.status_code} {r.text[:200]}")
        pr = r.json()
    return Delivered(pr["number"], f"{GITEA_PUBLIC}/pulls/{pr['number']}", branch, list(paths))
