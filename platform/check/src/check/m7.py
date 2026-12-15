"""Milestone 7 proof: the marimo app server.

1. apps.<domain> is behind oauth2-proxy: anonymous visitors go to Keycloak;
   `second` (a plain playground user) gets in and the gallery answers.
2. An app made from the marimo-app template, committed to main by the
   platform bot, runs on the server: every cell executes without an error
   (read through marimo's event stream, as a browser would), and it says its
   table doesn't exist yet instead of failing. Removed afterwards.
3. A commit that changes an app reloads it in an open session (git-sync and
   --watch).
4. An app that reads a personal schema fails: an app committed to main shows
   up in the gallery, and its read of jaco's schema and bucket is denied for
   the apps identity. The platform bot commits these test apps and removes
   them afterwards.
5. The server pod: service account marimo-apps, and its NetworkPolicies (only
   Traefik gets in; it reaches the sandbox, SeaweedFS, OpenBao, the model
   gateway and Gitea, but not Keycloak or the internet).

Run: uv run --project platform/check python -m check.m7
"""

from __future__ import annotations

import base64
import json
import os
import re
import socket
import ssl
import sys
import threading
import tempfile
import time
import uuid
from pathlib import Path

from . import gitea, kube, web
from .report import Report

USER, PASSWORD = "second", "demo"   # demo-only password
R = Report()

PERSONAL_APP = '''import marimo

app = marimo.App()


@app.cell
def _():
    import psycopg
    from playground_helpers import sandbox_url, s3_filesystem
    return psycopg, s3_filesystem, sandbox_url


@app.cell
def _(psycopg, sandbox_url):
    with psycopg.connect(sandbox_url()) as conn:
        conn.execute("SELECT * FROM jaco.walkthrough_stations").fetchall()
    return


@app.cell
def _(s3_filesystem):
    s3_filesystem().ls("user-jaco")
    return


if __name__ == "__main__":
    app.run()
'''


class Apps:
    def __init__(self) -> None:
        self.s = web.session()
        anon = web.session().get(web.url("apps", "/"), timeout=30, allow_redirects=False)
        self.anon = (anon.status_code, anon.headers.get("location", ""))
        page = web.open_protected(self.s, "apps", USER, PASSWORD)
        page.raise_for_status()
        self.home = page
        m = re.search(r'<marimo-server-token data-token="([^"]+)"', page.text)
        self.token = m.group(1) if m else ""

    def files(self) -> list[str]:
        r = self.s.post(web.url("apps", "/api/home/workspace_files"), json={"includeMarkdown": False},
                        headers={"Marimo-Server-Token": self.token}, timeout=30)
        r.raise_for_status()
        out = []

        def walk(nodes):
            for n in nodes:
                if n.get("isDirectory"):
                    walk(n.get("children", []))
                else:
                    out.append(n["path"].rsplit("/", 1)[-1])
        walk(r.json().get("files", []))
        return sorted(out)

    def ws_upgrade(self, file: str) -> str:
        """The browser's connection (/ws): just the WebSocket handshake through
        Traefik and oauth2-proxy, with the session cookie. Returns the status line."""
        host = f"apps.{web.DOMAIN}"
        cookie = "; ".join(f"{c.name}={c.value}" for c in self.s.cookies if host.endswith(c.domain.lstrip(".")))
        ctx = ssl.create_default_context(cafile=str(web.CA))
        with socket.create_connection((web.ingress_addr(host), 443), 10) as raw, ctx.wrap_socket(raw, server_hostname=host) as tls:
            tls.sendall((f"GET /ws?session_id=check-{uuid.uuid4().hex[:8]}&file={file} HTTP/1.1\r\nHost: {host}\r\n"
                         f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                         f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n"
                         f"Cookie: {cookie}\r\n\r\n").encode())
            return tls.recv(4096).decode(errors="replace").split("\r\n", 1)[0]

    def run(self, file: str, timeout: int = 180) -> dict:
        """Open an app the way the browser does and collect each cell's final
        output and errors, until the run completes."""
        cells: dict[str, dict] = {}
        params = {"session_id": "check-" + uuid.uuid4().hex[:8], "file": file}
        started = time.time()
        with self.s.get(web.url("apps", "/sse"), params=params, stream=True, timeout=(10, timeout)) as r:
            r.raise_for_status()
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data:"):
                    continue
                msg = json.loads(line[5:])
                if msg["op"] == "completed-run":
                    break
                if msg["op"] != "cell-op":
                    continue
                d = msg["data"]
                cell = cells.setdefault(d["cell_id"], {"output": None, "errors": [], "console": ""})
                out = d.get("output")
                if out:
                    cell["output"] = out
                    if out.get("channel") == "marimo-error":
                        # A cell below an mo.stop isn't run, and marimo reports that as an
                        # "ancestor-stopped" error: the app stopping on purpose, not failing.
                        cell["errors"] = [e.get("msg") or e.get("exception_message") or json.dumps(e)[:300]
                                          for e in (out.get("data") or []) if e.get("type") != "ancestor-stopped"]
                for c in (d.get("console") or []) if isinstance(d.get("console"), list) else [d.get("console")]:
                    if c and c.get("channel") == "stderr":
                        cell["console"] += str(c.get("data", ""))
        return {"cells": cells, "seconds": time.time() - started}


def text(cell: dict) -> str:
    out = cell.get("output") or {}
    data = out.get("data")
    return data if isinstance(data, str) else json.dumps(data or "")


def step1_gate(a: Apps) -> None:
    R.section(f"1. apps.{web.DOMAIN}, behind oauth2-proxy")
    code, loc = a.anon
    R.true("anonymous visitors are sent to Keycloak", code == 302 and f"auth.{web.DOMAIN}" in loc,
           f"{code} -> {loc.split('?')[0]}")
    R.true(f"{USER} (playground-users, not admin) gets the gallery", a.home.status_code == 200 and bool(a.token),
           f"HTTP {a.home.status_code}, marimo {re.search(r'data-version=.([0-9.]+)', a.home.text).group(1)}")
    files = a.files()
    R.true("the gallery lists the apps on main", isinstance(files, list), ", ".join(files) or "none yet")


def template_app(name: str, title: str) -> str:
    """The marimo-app template rendered as a person would (copier), for a table that doesn't exist."""
    import copier

    with tempfile.TemporaryDirectory() as d:
        copier.run_copy(str(web.ROOT / "sdk" / "templates" / "marimo-app"), d, defaults=True, quiet=True,
                        data={"app_name": name, "title": title, "table": f"curated.{name}"})
        return (Path(d) / "apps" / f"{name}.py").read_text()


def step2_app(a: Apps) -> None:
    R.section("2. An app from the template runs on the server")
    git = gitea.bot()
    stem = f"check_app_{uuid.uuid4().hex[:6]}"
    name, title = f"{stem}.py", "Check app"
    git.put(f"apps/{name}", template_app(stem, title), f"check: add {name}")
    try:
        if not R.true("committed to main, it shows up in the gallery", wait_listed(a, name, True), name):
            return
        page = a.s.get(web.url("apps", "/"), params={"file": name}, timeout=30)
        R.expect("app page", (200, title),
                 (page.status_code, (re.search(r"<title>([^<]*)</title>", page.text) or [None, None])[1]))
        status = a.ws_upgrade(name)
        R.true("the browser's WebSocket (/ws) upgrades through Traefik and oauth2-proxy", " 101 " in status + " ", status)
        res = a.run(name)
        cells = res["cells"]
        errors = {cid: c["errors"] or c["console"][-200:] for cid, c in cells.items()
                  if c["errors"] or "Traceback" in c["console"]}
        R.true("every cell ran without an error", bool(cells) and not errors,
               f"{len(cells)} cells in {res['seconds']:.0f}s" if not errors else json.dumps(errors)[:400])
        html = " ".join(text(c) for c in cells.values())
        R.true("its table doesn't exist: the app says so instead of failing", "doesn't exist yet" in html)
    finally:
        git.delete(f"apps/{name}", f"check: remove {name}")
    R.true("removed again", wait_listed(a, name, False))


def step3_live_edit(a: Apps) -> None:
    R.section("3. A commit to main reloads an open app (git-sync, marimo run --watch)")
    git = gitea.bot()
    name = f"check_live_{uuid.uuid4().hex[:6]}.py"
    src = ('import marimo\napp = marimo.App()\n\n\n@app.cell\ndef _():\n'
           '    import marimo as mo\n    mo.md("version one")\n    return\n')
    git.put(f"apps/{name}", src, f"check: add {name}")
    ops: list[str] = []

    def listen():
        params = {"session_id": "check-" + uuid.uuid4().hex[:8], "file": name}
        try:
            with a.s.get(web.url("apps", "/sse"), params=params, stream=True, timeout=(10, 30)) as r:
                for line in r.iter_lines(decode_unicode=True):
                    if line and line.startswith("data:"):
                        ops.append(json.loads(line[5:])["op"])
                        if ops[-1] == "reload":
                            return
        except Exception:  # noqa: BLE001 - the read timeout ends the listener
            pass

    try:
        wait_listed(a, name, True)
        t = threading.Thread(target=listen, daemon=True)
        t.start()
        for _ in range(30):
            if "completed-run" in ops:
                break
            time.sleep(0.5)
        git.put(f"apps/{name}", src.replace("version one", "version two"), f"check: edit {name}")
        t.join(25)
        R.true("a commit that changes the app reloads it in an open session", "reload" in ops,
               "reload event received" if "reload" in ops else f"events: {sorted(set(ops))}")
    finally:
        git.delete(f"apps/{name}", f"check: remove {name}")


def wait_listed(a: Apps, name: str, present: bool, timeout: int = 60) -> bool:
    for _ in range(timeout):
        if (name in a.files()) == present:
            return True
        time.sleep(1)
    return False


def step3_personal_schema(a: Apps) -> None:
    R.section("4. An app reading a personal schema fails")
    git = gitea.bot()
    name = f"check_personal_{uuid.uuid4().hex[:6]}.py"
    git.put(f"apps/{name}", PERSONAL_APP, f"check: add {name}")
    try:
        R.true("a new app committed to main shows up in the gallery", wait_listed(a, name, True), name)
        cells = a.run(name)["cells"]
        errs = [e for c in cells.values() for e in c["errors"]]
        # In run mode marimo shows viewers only an error id; the cause is in
        # the server's log under that id.
        ids = re.findall(r"An internal error occurred: ([0-9a-f-]{36})", " ".join(errs))
        R.true("the app fails, and viewers see only an error id (no details)", len(set(ids)) >= 2 and
               not any("jaco" in e for e in errs), f"{len(set(ids))} failing cells")
        log = kube.kubectl("-n", "vetinari", "logs", "deploy/marimo-apps", "--since=10m").stdout
        causes = dict(re.findall(r"\(error_id=([0-9a-f-]{36})\) (.+)", log))
        found = [causes.get(i, "") for i in dict.fromkeys(ids)]
        R.true("reading jaco's schema is denied (server log)",
               any("permission denied for schema jaco" in c for c in found),
               next((c for c in found if "schema" in c), " | ".join(found))[:120])
        R.true("listing jaco's bucket is denied (server log)", any("Access Denied" in c for c in found),
               next((c for c in found if "Access" in c), " | ".join(found))[:120])
    finally:
        git.delete(f"apps/{name}", f"check: remove {name}")
    R.true("removed again", wait_listed(a, name, False))


NETCHECK = r"""
import json, socket
def tcp(host, port):
    try:
        socket.create_connection((host, port), 5).close(); return "open"
    except OSError:
        return "blocked"
print(json.dumps({
    "sandbox": tcp("sandbox-rw.vetinari.svc", 5432),
    "seaweedfs": tcp("seaweedfs-s3.vetinari.svc", 8333),
    "openbao": tcp("openbao.vetinari.svc", 8200),
    "gateway": tcp("mlflow-gateway.vetinari.svc", 5000),
    "gitea": tcp("gitea.vetinari.svc", 3000),
    "keycloak": tcp("keycloak.vetinari.svc", 8080),
    "internet": tcp("1.1.1.1", 443),
}))
"""

INBOUND = r"""
import json, socket, time
for _ in range(30):
    try:
        socket.getaddrinfo("kubernetes.default.svc", 443); break
    except OSError:
        time.sleep(1)
time.sleep(5)
try:
    socket.create_connection(("marimo-apps.vetinari.svc", 80), 5).close(); r = "open"
except OSError:
    r = "blocked"
print(json.dumps({"apps": r}))
"""


def step4_pod() -> None:
    R.section("5. The app server pod")
    pod = kube.kubectl("-n", "vetinari", "get", "pods", "-l", "app.kubernetes.io/name=marimo-apps",
                       "-o", "jsonpath={.items[0].metadata.name} {.items[0].spec.serviceAccountName}").stdout.split()
    R.expect("service account", "marimo-apps", pod[1] if len(pod) > 1 else None)
    args = kube.kubectl("-n", "vetinari", "get", "deploy", "marimo-apps",
                        "-o", "jsonpath={.spec.template.spec.containers[0].args[0]}").stdout
    R.true("marimo run <git-sync checkout>/apps --headless --watch --no-token", all(f in args for f in (
        "marimo run /git/repo/current/apps", "--headless", "--watch", "--no-token")))
    p = kube.exec_python("vetinari", pod[0], NETCHECK)
    try:
        res = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        R.bad(f"netcheck in the app pod: {(p.stdout + p.stderr)[-200:]}")
        res = {}
    for target, want in [("sandbox", "open"), ("seaweedfs", "open"), ("openbao", "open"), ("gateway", "open"),
                         ("gitea", "open"), ("keycloak", "blocked"), ("internet", "blocked")]:
        if res:
            R.expect(f"from the app pod: {target}", want, res.get(target))
    out = kube.run_pod("vetinari", "m7-inbound", INBOUND)
    try:
        R.expect("a plain pod in data can't reach the app server directly", "blocked", json.loads(out)["apps"])
    except (ValueError, KeyError):
        R.bad(f"inbound check pod: {out[:200]}")


def main() -> int:
    a = R.run("sign in to the app server through Keycloak", Apps)
    if a is None:
        return 1
    R.run("gate", lambda: step1_gate(a))
    R.run("template app", lambda: step2_app(a))
    R.run("live edit", lambda: step3_live_edit(a))
    R.run("personal schema", lambda: step3_personal_schema(a))
    R.run("pod", step4_pod)
    print()
    print("MILESTONE 7: all checks passed" if R.failed == 0 else f"MILESTONE 7: {R.failed} checks FAILED")
    return 1 if R.failed else 0


if __name__ == "__main__":
    sys.exit(main())
