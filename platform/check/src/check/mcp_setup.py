"""task mcp: connect your local Claude Code to your notebook server's MCP
endpoints (Jupyter and marimo).

    task mcp                    as jaco (asks for the password; demo: demo)
    task mcp FOR=second
    task mcp DIR=~/work/pp      where to clone playground/projects (default ../playground-projects)
    task mcp SCOPE=user         register for every directory, not just that clone
    task mcp PRINT=1            print the claude commands instead of running them

What it does:
1. signs in to JupyterHub through Keycloak and starts your server if needed;
2. creates a JupyterHub token that can only reach your own server, valid for
   7 days (JupyterHub → Token page lists and revokes it);
3. checks that both MCP endpoints answer with it;
4. clones playground/projects from Gitea into DIR (if it isn't there yet):
   its CLAUDE.md tells Claude Code how to work with the platform. git in the
   clone logs in with your Gitea token from OpenBao (see task git-login);
5. registers the endpoints with Claude Code (`claude mcp add`) for DIR, as
   playground-jupyter and playground-marimo. The token is stored in Claude
   Code's own config (~/.claude.json), never in a repository.

Then: cd DIR && claude
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
import time

from pathlib import Path

from . import git_setup, identity, web
from .m5 import hub_api

TOKEN_DAYS = 7
NAMES = {"jupyter": "playground-jupyter", "marimo": "playground-marimo"}


def endpoints(user: str) -> dict[str, str]:
    return {"jupyter": web.url("hub", f"/user/{user}/mcp"),
            "marimo": web.url("hub", f"/user/{user}/marimo/mcp/server")}


def mcp_initialize(url: str, token: str) -> tuple[int, str]:
    """An MCP `initialize` over streamable HTTP: (status, server name)."""
    s = web.session()
    body = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "playground-check", "version": "1"}}}
    r = s.post(url, json=body, timeout=120, headers={
        "Authorization": f"token {token}", "Accept": "application/json, text/event-stream"})
    text = r.text
    for line in text.splitlines():           # SSE framing: data: {...}
        if line.startswith("data:"):
            text = line[5:]
            break
    try:
        info = json.loads(text).get("result", {}).get("serverInfo", {})
        return r.status_code, f"{info.get('name')} {info.get('version', '')}".strip()
    except ValueError:
        return r.status_code, text.strip()[:120]


ENVRC_LINE = "export NODE_EXTRA_CA_CERTS={ca}"


def write_envrc(workdir: Path) -> str:
    """An .envrc in the clone that makes Claude Code trust the demo's CA.
    Node ignores the system's trusted certificates and reads
    NODE_EXTRA_CA_CERTS only at startup; Claude Code doesn't take it from a
    project's settings, and an export in devbox shell (a subshell) doesn't
    reach a `claude` started elsewhere. direnv sets it in any shell in the
    clone once the person runs `direnv allow`. Kept out of git through
    .git/info/exclude: the path is per machine."""
    envrc, line = workdir / ".envrc", ENVRC_LINE.format(ca=web.CA)
    text = envrc.read_text() if envrc.exists() else ""
    state = "present"
    if line not in text.splitlines():
        if text and not text.endswith("\n"):
            text += "\n"
        if not text:
            text = ("# Written by task mcp (data-playground): Node, and so Claude Code, ignores the\n"
                    "# system's trusted certificates; this makes it trust the demo's mkcert CA.\n")
        envrc.write_text(text + line + "\n")
        state = "written"
    exclude = workdir / ".git" / "info" / "exclude"
    ex = exclude.read_text() if exclude.exists() else ""
    if ".envrc" not in ex.splitlines():
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_text(ex + ("\n" if ex and not ex.endswith("\n") else "") + ".envrc\n")
    return state


def server_state(s, user: str) -> dict:
    return hub_api(s, "GET", f"/users/{user}").json().get("servers", {}).get("", {})


def ensure_server(s, user: str) -> None:
    state = server_state(s, user)
    if state.get("ready"):
        return
    if not state:
        r = hub_api(s, "POST", f"/users/{user}/server")
        if r.status_code not in (201, 202):
            raise SystemExit(f"starting your server failed: HTTP {r.status_code} {r.text[:200]}")
    print("  starting your notebook server (a minute or two)...", flush=True)
    for _ in range(200):
        if server_state(s, user).get("ready"):
            return
        time.sleep(3)
    raise SystemExit("your server didn't become ready; check the hub's control panel")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="task mcp", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--user", default=os.environ.get("MCP_USER") or "jaco")
    p.add_argument("--scope", default=os.environ.get("MCP_SCOPE") or "local", choices=["local", "user"])
    p.add_argument("--print-only", action="store_true", default=bool(os.environ.get("MCP_PRINT")))
    p.add_argument("--dir", default=os.environ.get("MCP_DIR") or str(web.ROOT.parent / "playground-projects"))
    a = p.parse_args(argv)
    password = os.environ.get("MCP_PASSWORD") or getpass.getpass(f"Keycloak password for {a.user}: ")

    print(f"1. signing in to JupyterHub as {a.user}", flush=True)
    s = web.session()
    web.hub_login(s, a.user, password)
    ensure_server(s, a.user)
    print("   server ready")

    print(f"2. JupyterHub token for Claude Code (your server only, {TOKEN_DAYS} days)")
    r = hub_api(s, "POST", f"/users/{a.user}/tokens", json={
        "note": "Claude Code MCP (task mcp)", "expires_in": TOKEN_DAYS * 86400,
        "scopes": [f"access:servers!user={a.user}"]})
    if r.status_code not in (200, 201):
        raise SystemExit(f"creating the token failed: HTTP {r.status_code} {r.text[:200]}")
    token = r.json()["token"]

    print("3. checking the MCP endpoints")
    eps = endpoints(a.user)
    for kind, url in eps.items():
        status, name = mcp_initialize(url, token)
        mark = "ok" if status == 200 else "FAILED"
        print(f"   {mark:6} {NAMES[kind]:20} {url}  ({status}: {name})")
        if kind == "marimo" and status != 200:
            print("          marimo's endpoint exists while the marimo editor runs: open marimo once "
                  "in JupyterLab (an open notebook is what the agent works on), then run task mcp again.")

    workdir = Path(os.path.expanduser(a.dir)).resolve()
    print(f"4. playground/projects in {workdir}")
    if (workdir / ".git").exists():
        print("   already cloned (git pull to update)")
    else:
        bao = identity.bao_login(a.user, password)
        git_token = identity.bao_read(bao, f"kv/data/playground/git/{a.user}").json()["data"]["data"]["token"]
        # The token goes in through git's environment config, so it isn't
        # stored in the clone; the CA path is (it isn't secret).
        env = {**os.environ, "GIT_CONFIG_COUNT": "2",
               "GIT_CONFIG_KEY_0": "http.extraHeader", "GIT_CONFIG_VALUE_0": f"Authorization: token {git_token}",
               "GIT_CONFIG_KEY_1": "http.sslCAInfo", "GIT_CONFIG_VALUE_1": str(web.CA)}
        res = subprocess.run(["git", "clone", "-q", web.url("git", "/playground/projects.git"), str(workdir)],
                             env=env, capture_output=True, text=True)
        if res.returncode != 0:
            raise SystemExit(f"   clone failed: {res.stderr.strip()[-300:]}")
        print("   cloned (read the conventions in CLAUDE.md)")
    git_setup.configure(workdir, a.user)
    print("   git pull/push there log in with your token from OpenBao (asks for your Keycloak password "
          f"once, then remembers it in memory for {git_setup.CACHE_SECONDS // 3600} hours)")

    print(f"5. registering with Claude Code (scope {a.scope}, in {workdir})")
    claude = shutil.which("claude")
    cmds = [["claude", "mcp", "add", "--scope", a.scope, "--transport", "http", NAMES[k], url,
             "--header", f"Authorization: token {token}"] for k, url in eps.items()]
    if a.print_only or not claude:
        if not claude:
            print("   (claude isn't on PATH; run these yourself)")
        for c in cmds:
            print("   " + " ".join(f"'{x}'" if " " in x else x for x in c))
    else:
        for c, k in zip(cmds, eps):
            subprocess.run(["claude", "mcp", "remove", "--scope", a.scope, NAMES[k]], capture_output=True,
                           cwd=workdir)
            res = subprocess.run(c, capture_output=True, text=True, cwd=workdir)
            print(f"   {NAMES[k]}: {'added' if res.returncode == 0 else res.stderr.strip()[:200]}")

    ca = web.CA
    print(f"6. {workdir}/.envrc: {write_envrc(workdir)} (sets NODE_EXTRA_CA_CERTS; kept out of git)")
    if shutil.which("direnv"):
        trust = f"Once: cd {workdir} && direnv allow   (then every shell there trusts the demo's certificates)"
    else:
        trust = f"direnv isn't installed; before starting Claude Code, in the same shell:\n   export NODE_EXTRA_CA_CERTS={ca}"
    print(f"""
{trust}
Make sure *.playground.localhost resolves (task hosts INSTALL=1 once).
Then: cd {workdir} && claude   (restart a session that was already open there)
and ask, for example: "Use playground-jupyter to list the registered sources".
The token expires in {TOKEN_DAYS} days; JupyterHub's Token page revokes it sooner.""")
    return 0


if __name__ == "__main__":
    sys.exit(main())
