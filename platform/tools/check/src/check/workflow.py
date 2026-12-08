"""Proof of the projects workflow: from a template to a running app and a
deployed asset, through a pull request in Gitea.

1. Each person's git token is in OpenBao (their own login reads it; reading
   someone else's is denied) and works against Gitea.
2. second renders the marimo-app and pipeline-asset templates (copier), and
   pushes them to a branch. Pushing to main directly is refused.
3. second opens a pull request and merges it (the demo needs no approval).
4. The app shows up at apps.playground.localhost and runs (git-sync); the
   asset shows up in Dagster (image rebuilt from main by pipelines-ci).
5. Cleanup: the platform bot removes both files from main again (and the
   asset leaves Dagster).

Run: uv run --project platform/tools/check python -m check.workflow
"""

from __future__ import annotations

import base64
import sys
import tempfile
import time
import uuid
from pathlib import Path

import copier

from . import identity, web
from .gitea import REPO, Git, bot
from .m6 import Dagster
from .m7 import Apps
from .report import Report

AUTHOR, REVIEWER, PASSWORD = "second", "jaco", "demo"   # demo-only password
TEMPLATES = web.ROOT / "sdk" / "templates"
R = Report()


def user_token(user: str) -> tuple[str, int]:
    bao = identity.bao_login(user, PASSWORD)
    own = identity.bao_read(bao, f"kv/data/playground/git/{user}")
    other = identity.bao_read(bao, f"kv/data/playground/git/{AUTHOR if user == REVIEWER else REVIEWER}")
    return own.json()["data"]["data"]["token"], other.status_code


def render(name: str) -> dict[str, str]:
    """The files the two templates produce for `name`, as a person would get
    them with `copier copy` in their clone."""
    with tempfile.TemporaryDirectory() as d:
        copier.run_copy(str(TEMPLATES / "marimo-app"), d, data={"app_name": name, "title": f"Check {name}"},
                        defaults=True, quiet=True)
        copier.run_copy(str(TEMPLATES / "pipeline-asset"), d, data={"asset_name": name, "group_name": "checks"},
                        defaults=True, quiet=True)
        return {str(p.relative_to(d)): p.read_text() for p in Path(d).rglob("*") if p.is_file()}


def wait(what: str, cond, timeout: int, every: float = 3):
    deadline = time.time() + timeout
    started = time.time()
    while time.time() < deadline:
        try:
            if cond():
                return time.time() - started
        except Exception:  # noqa: BLE001 - a service mid-restart; try again
            pass
        time.sleep(every)
    raise RuntimeError(f"timed out after {timeout}s waiting for {what}")


def dagster_assets(d: Dagster) -> set[str]:
    return {"/".join(a["assetKey"]["path"]) for a in d.gql("{ assetNodes { assetKey { path } } }")["assetNodes"]}


def main(summary: bool = True) -> int:
    name = f"check_{uuid.uuid4().hex[:6]}"
    branch = f"{AUTHOR}/{name}"

    R.section("1. Git tokens in OpenBao")
    tokens = {}
    for user in (AUTHOR, REVIEWER):
        tok, other = user_token(user)
        tokens[user] = Git(tok)
        me = tokens[user].call("GET", "/user").json().get("login")
        R.expect(f"{user}'s token (read with their own OpenBao login) signs in to Gitea as", user, me)
        R.expect(f"{user} reading the other person's git token", 403, other)
    author = tokens[AUTHOR]

    R.section(f"2. {AUTHOR}: templates, a branch and a push")
    files = R.run("render the templates", lambda: render(name))
    if not files:
        return 1
    R.expect("copier rendered an app and an asset", sorted([f"apps/{name}.py", f"pipelines/pipelines/assets/{name}.py"]),
             sorted(files))
    ops = [{"operation": "create", "path": p, "content": base64.b64encode(c.encode()).decode()} for p, c in files.items()]
    direct = author.change_files(ops, f"Add {name} straight to main")
    R.true("pushing to main directly is refused", direct.status_code in (403, 404, 422),
           f"HTTP {direct.status_code}: {direct.text.strip()[:80]}")
    pushed = author.change_files(ops, f"Add the {name} app and asset", branch="main", new_branch=branch)
    R.expect(f"push to branch {branch}", 201, pushed.status_code)

    R.section("3. Pull request, merged by its author")
    pr = author.call("POST", f"{REPO}/pulls", json={"head": branch, "base": "main", "title": f"Add {name}",
                                                     "body": "Made from the marimo-app and pipeline-asset templates."})
    if not R.expect("pull request opened", 201, pr.status_code):
        return 1
    n = pr.json()["number"]
    merged = author.call("POST", f"{REPO}/pulls/{n}/merge", json={"Do": "merge", "delete_branch_after_merge": True})
    R.expect(f"{AUTHOR} merges their own pull request (no approval needed in the demo)", 200, merged.status_code)
    merged_at = time.time()

    R.section("4. What main runs")
    try:
        apps = Apps()
        took = R.run("app in the gallery", lambda: wait("the app in the gallery", lambda: f"{name}.py" in apps.files(), 120))
        if took is not None:
            R.ok(f"the app is in the gallery {time.time() - merged_at:.0f}s after the merge")
            cells = apps.run(f"{name}.py")["cells"]
            errors = [e for c in cells.values() for e in c["errors"]]
            R.true("and runs without errors (reading curated as apps_reader)", bool(cells) and not errors,
                   f"{len(cells)} cells" if not errors else "; ".join(errors)[:200])
        d = Dagster()
        took = R.run("asset in Dagster", lambda: wait("the asset in Dagster", lambda: name in dagster_assets(d), 900, 10))
        if took is not None:
            R.ok(f"the asset is in Dagster {time.time() - merged_at:.0f}s after the merge (image rebuilt from main)")
            R.expect("code location", "LOADED", d.location_status())
    finally:
        R.section("5. Cleanup (the platform bot, straight to main)")
        b = bot()
        shas = {p: b.call("GET", f"{REPO}/contents/{p}").json().get("sha") for p in files}
        rm = [{"operation": "delete", "path": p, "sha": s} for p, s in shas.items() if s]
        if rm:
            R.expect("files removed from main", 201, b.change_files(rm, f"Remove the {name} check").status_code)
        b.call("DELETE", f"{REPO}/branches/{branch.replace('/', '%2F')}")
        R.run("app gone", lambda: wait("the app to leave the gallery", lambda: f"{name}.py" not in Apps().files(), 120))
        R.run("asset gone", lambda: wait("the asset to leave Dagster",
                                         lambda: name not in dagster_assets(Dagster()), 900, 10))
        R.ok("app and asset gone again")
    if summary:
        print()
        print("PROJECTS WORKFLOW: all checks passed" if R.failed == 0 else f"PROJECTS WORKFLOW: {R.failed} checks FAILED")
    return 1 if R.failed else 0


if __name__ == "__main__":
    sys.exit(main())
