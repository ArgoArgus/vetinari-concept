"""playgroundctl projects-sync: keep the seed copy in projects/ and Gitea's main in step.

projects/ in this repository seeds playground/projects in Gitea once; after
that, Gitea is where pipelines, apps and widgets change, and this copy drifts.
Each file has one owner:

- the platform owns the guidance it ships (PLATFORM_OWNED: CLAUDE.md, the
  READMEs, .gitignore, the Claude Code skills in .claude/): the copy here is
  the source, and differences go to Gitea as a pull request from the bot
  (never straight to main), for a person to merge;
- people own everything else (pipelines, apps, widgets, scopes.py, catalog notes): Gitea's
  main is the source, and differences come back into the copy here.

    playgroundctl projects-sync            # what differs, which way it would go
    playgroundctl projects-sync --push     # a pull request with the platform's files
    playgroundctl projects-sync --pull     # the people's files from main into projects/ here

Files are compared by their git blob hash, so nothing is downloaded to compare.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import time
from pathlib import Path

from . import backends as b
from .widgets import REPO, bot_api, tracked_files

PLATFORM_OWNED = ("CLAUDE.md", "README.md", "apps/README.md", "widgets/README.md", "catalog/README.md", ".gitignore",
                  ".claude/")
SEED = Path("projects")
# The bot calls Gitea from inside its pod, so Gitea's own links point at localhost: print the address people use.
GITEA_PUBLIC = os.environ.get("GITEA_PUBLIC_URL", f"https://git.{b.DOMAIN}").rstrip("/")


def say(msg: str) -> None:
    print(msg, flush=True)


def platform_owned(rel: str) -> bool:
    return any(rel == p or (p.endswith("/") and rel.startswith(p)) for p in PLATFORM_OWNED)


def blob_sha(data: bytes) -> str:
    """git's object id for a file's content."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def seed_files() -> dict[str, bytes]:
    return {f.relative_to(SEED).as_posix(): f.read_bytes() for f in tracked_files(["."])}


def main_tree(token: str) -> dict[str, str]:
    """{path: blob sha} of every file on Gitea's main."""
    out: dict[str, str] = {}
    for page in range(1, 50):
        status, body = bot_api(token, "GET", f"{REPO}/git/trees/main?recursive=true&per_page=1000&page={page}")
        if status != 200:
            raise b.CommandError(f"reading main's files: HTTP {status} {str(body)[:200]}")
        out.update({e["path"]: e["sha"] for e in body.get("tree", []) if e.get("type") == "blob"})
        if not body.get("truncated"):
            return out
    raise b.CommandError("main has more files than projects-sync pages through")


def plan(seed: dict[str, bytes], main: dict[str, str]) -> dict[str, list[str]]:
    """Which files differ, by owner and direction."""
    out: dict[str, list[str]] = {"push": [], "pull": [], "seed_only": [], "main_only_platform": []}
    for rel in sorted(set(seed) | set(main)):
        here, there = seed.get(rel), main.get(rel)
        if here is not None and there is not None and blob_sha(here) == there:
            continue
        if platform_owned(rel):
            (out["push"] if here is not None else out["main_only_platform"]).append(rel)
        else:
            (out["pull"] if there is not None else out["seed_only"]).append(rel)
    return out


def bot_token() -> str:
    creds = b.kv_get("playground/services/git")
    if not creds or not b.gitea_deployed():
        raise b.CommandError("Gitea or the bot's token isn't ready yet")
    return creds["token"]


def cmd_projects_sync(a: argparse.Namespace) -> None:
    token = bot_token()
    seed, main = seed_files(), main_tree(token)
    p = plan(seed, main)
    if not any(p.values()):
        say(f"projects: the copy here and Gitea's main match ({len(seed)} files)")
        return
    for rel in p["push"]:
        say(f"  platform -> Gitea  {rel}" + ("" if rel in main else "  (new)"))
    for rel in p["main_only_platform"]:
        say(f"  only on Gitea      {rel}  (platform-owned, not in projects/ here: add it here or remove it there)")
    for rel in p["pull"]:
        say(f"  Gitea -> here      {rel}" + ("" if rel in seed else "  (new)"))
    for rel in p["seed_only"]:
        say(f"  only here          {rel}  (gone from main; --pull removes it here)")
    if a.push:
        push(token, seed, main, p["push"])
    if a.pull:
        pull(token, p["pull"], p["seed_only"])
    if not (a.push or a.pull):
        say("projects-sync --push opens a pull request with the platform's files; --pull brings the rest here.")


def push(token: str, seed: dict[str, bytes], main: dict[str, str], paths: list[str]) -> None:
    if not paths:
        say("push: the platform's files already match main")
        return
    branch = "platform/projects-sync-" + time.strftime("%Y%m%d-%H%M%S")
    ops = [{"operation": "update" if rel in main else "create", "path": rel,
            "content": base64.b64encode(seed[rel]).decode(), **({"sha": main[rel]} if rel in main else {})}
           for rel in paths]
    status, body = bot_api(token, "POST", f"{REPO}/contents",
                           {"files": ops, "branch": "main", "new_branch": branch,
                            "message": "Platform guidance from the platform repository: " + ", ".join(paths[:4]) +
                                       (f" and {len(paths) - 4} more" if len(paths) > 4 else ""),
                            "author": {"name": "playground-bot", "email": f"bot@{b.DOMAIN}"}})
    if status != 201:
        raise b.CommandError(f"commit to {branch}: HTTP {status} {str(body)[:300]}")
    status, pr = bot_api(token, "POST", f"{REPO}/pulls", {
        "head": branch, "base": "main", "title": "Platform guidance: " + ", ".join(paths[:3]) +
                                                 (" ..." if len(paths) > 3 else ""),
        "body": "From `playgroundctl projects-sync --push`: the platform-owned files (" + ", ".join(PLATFORM_OWNED) +
                ") as the platform repository has them. Review and merge; nothing reaches main without it."})
    if status != 201:
        raise b.CommandError(f"pull request: HTTP {status} {str(pr)[:300]}")
    say(f"push: pull request #{pr['number']} with {len(paths)} file(s): "
        f"{GITEA_PUBLIC}/playground/projects/pulls/{pr['number']}")


def pull(token: str, paths: list[str], gone: list[str]) -> None:
    for rel in paths:
        status, body = bot_api(token, "GET", f"{REPO}/contents/{rel}?ref=main")
        if status != 200 or not isinstance(body, dict) or body.get("encoding") != "base64":
            raise b.CommandError(f"reading {rel} from main: HTTP {status}")
        target = SEED / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(body["content"]))
    for rel in gone:
        (SEED / rel).unlink()
    say(f"pull: {len(paths)} file(s) updated from main, {len(gone)} removed, in projects/ (commit them here)")


def add_parsers(sub) -> None:
    sp = sub.add_parser("projects-sync", help="compare projects/ here with Gitea's main; --push opens a pull request "
                                              "with the platform's files, --pull brings the rest here")
    sp.add_argument("--push", action="store_true", help="a bot pull request with the platform-owned files that differ")
    sp.add_argument("--pull", action="store_true", help="update projects/ here with the other files from main")
    sp.set_defaults(fn=cmd_projects_sync)
