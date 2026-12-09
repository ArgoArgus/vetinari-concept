"""task git-login: let git in a workstation clone of playground/projects log in by
itself, with your Gitea token fetched from OpenBao when git needs it.

    task git-login                       ../playground-projects, as jaco
    task git-login FOR=second DIR=~/work/pp

Sets, in that clone only and for git.playground.localhost only:
- the helper list: git's in-memory `cache` (8 hours), then
  platform/git-credential/git-credential-playground, which signs in through
  Keycloak (asks for your password) and reads the token from OpenBao;
- your user name, and the demo's CA certificate.
Nothing secret is written: not the token, not the password.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import web

HELPER = web.ROOT / "platform" / "tools" / "git" / "git-credential-playground"
CACHE_SECONDS = 8 * 3600
KEY = f"credential.https://git.{web.DOMAIN}"


def configure(workdir: Path, user: str) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(workdir), "config", "--local", *args], check=True)

    # An empty first entry drops any global helpers for this host; then the
    # in-memory cache, then the playground helper.
    git("--replace-all", f"{KEY}.helper", "")
    git("--add", f"{KEY}.helper", f"cache --timeout={CACHE_SECONDS}")
    git("--add", f"{KEY}.helper", f"!'{HELPER}' --user {user} --ca '{web.CA}'")
    git(f"{KEY}.username", user)
    git("http.sslCAInfo", str(web.CA))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="task git-login", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--user", default=os.environ.get("GIT_LOGIN_USER") or "jaco")
    p.add_argument("--dir", default=os.environ.get("GIT_LOGIN_DIR") or str(web.ROOT.parent / "playground-projects"))
    a = p.parse_args(argv)
    workdir = Path(os.path.expanduser(a.dir)).resolve()
    if not (workdir / ".git").exists():
        raise SystemExit(f"{workdir} isn't a git clone (task mcp clones playground/projects)")
    configure(workdir, a.user)
    print(f"{workdir}: git logs in to git.{web.DOMAIN} as {a.user} with the token from OpenBao.")
    print("The first pull or push asks for your Keycloak password; git remembers the result in memory "
          f"for {CACHE_SECONDS // 3600} hours (git credential-cache exit forgets it now).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
