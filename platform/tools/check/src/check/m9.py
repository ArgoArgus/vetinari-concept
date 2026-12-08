"""Milestone 9 proof: outside sources and stores, MCP for local agents, PDF
export.

Nothing outside the machine is contacted: the "outside" database and bucket
are throwaway in-cluster fixtures registered through the same commands as
real ones (a database with its own read-only login in the sandbox Postgres,
check/fixture.py, and a test bucket and key in SeaweedFS reached through the
egress proxy). They are removed at the end.

1. playgroundctl add-source / add-store: checked from inside the cluster,
   saved to OpenBao, listed by `sources`.
2. MCP to jaco's notebook server (playground-jupyter), with a JupyterHub
   token as Claude Code uses it: run code in a kernel that reads the new
   source and store with playground_helpers, as jaco. The proxy refuses
   hosts that aren't registered.
3. Apps read registered sources (and still not anyone's own bucket).
4. marimo's MCP endpoint (playground-marimo) answers and offers its tools.
5. marimo exports a notebook to PDF in the notebook server.

Run: uv run --project platform/tools/check python -m check.m9 [--keep]
"""

from __future__ import annotations

import json
import secrets
import subprocess
import sys

from . import fixture, kube, web
from .m5 import fresh_server, hub_api
from .mcp_client import MCP, MCPError
from .report import Report

USER, PASSWORD = "jaco", "demo"   # demo-only password
SOURCE, STORE, BUCKET = fixture.NAME, "partner-test", "outside-test"
R = Report()


def ctl(*args: str, stdin: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(["uv", "run", "--quiet", "--project", str(web.ROOT / "platform/tools/playgroundctl"),
                           "playgroundctl", *args], input=stdin, capture_output=True, text=True, env=kube.ENV)


def bao_root(*args: str) -> str:
    return kube.kubectl("-n", "local-infra", "exec", "-i", "openbao-0", "--", "env",
                        "BAO_ADDR=http://127.0.0.1:8200", "BAO_TOKEN=root", "bao", *args).stdout


# --- fixtures: an "outside" database login and bucket, inside the cluster ----------

def make_fixtures() -> tuple[str, dict]:
    pw = fixture.create()
    keys = {"access_key_id": "OUTSIDETEST" + secrets.token_hex(4).upper(), "secret_access_key": secrets.token_urlsafe(30)}
    kube.kubectl("-n", "data", "exec", "-i", "deploy/seaweedfs", "--", "weed", "shell", input=(
        f"s3.bucket.create -name {BUCKET}\n"
        f"s3.configure -user {BUCKET} -access_key {keys['access_key_id']} -secret_key {keys['secret_access_key']} "
        f"-buckets {BUCKET} -actions Read,List -apply\n"))
    # One file in it, written with the admin keys: a small parquet file made here.
    admin = json.loads(bao_root("kv", "get", "-mount=kv", "-format=json", "playground/services/s3/admin"))["data"]["data"]
    write = r"""
import json, sys, pandas as pd, s3fs
k = json.loads(sys.stdin.readline())
fs = s3fs.S3FileSystem(key=k["access_key_id"], secret=k["secret_access_key"],
                       client_kwargs={"endpoint_url": "http://seaweedfs-s3.data.svc:8333", "region_name": "us-east-1"})
with fs.open("outside-test/exports/things.parquet", "wb") as f:
    pd.DataFrame({"id": range(1, 51), "name": [f"thing {i}" for i in range(1, 51)]}).to_parquet(f)
print(json.dumps({"ok": fs.exists("outside-test/exports/things.parquet")}))
"""
    out = kube.run_pod("data", "m9-fixture", write, image=notebook_image(), input=json.dumps(admin) + "\n")
    if not json.loads(out or "{}").get("ok"):
        raise RuntimeError(f"fixture file failed: {out[:200]}")
    return pw, keys


def drop_fixtures() -> None:
    fixture.drop()
    kube.kubectl("-n", "data", "exec", "-i", "deploy/seaweedfs", "--", "weed", "shell", check=False, input=(
        f"s3.configure -user {BUCKET} -delete -apply\ns3.bucket.delete -name {BUCKET}\n"))


def notebook_image() -> str:
    return kube.kubectl("-n", "data", "get", "deploy", "marimo-apps", "-o",
                        "jsonpath={.spec.template.spec.containers[?(@.name=='marimo')].image}").stdout.strip()


# --- 1. registering ------------------------------------------------------------------

def step1_register(pw: str, keys: dict) -> None:
    R.section("1. Register an outside database and bucket (in-cluster fixtures)")
    p = fixture.register(pw, SOURCE)
    print("\n".join("        " + ln for ln in p.stdout.strip().splitlines()))
    R.true("add-source: checked from inside the cluster and saved", p.returncode == 0 and "saved:" in p.stdout,
           p.stderr.strip()[-200:] if p.returncode else "")
    R.true("the probe found the login read-only", "read-only: yes" in p.stdout)
    p = ctl("add-store", STORE, "--endpoint", "http://seaweedfs-s3.data.svc:8333", "--bucket", BUCKET,
            "--prefix", "exports", "--url-style", "path", "--access-key-id", keys["access_key_id"],
            "--description", "m9 check: a throwaway outside bucket", "--secret-stdin",
            stdin=keys["secret_access_key"] + "\n")
    print("\n".join("        " + ln for ln in p.stdout.strip().splitlines()))
    R.true("add-store: listed through the egress proxy and saved", p.returncode == 0 and "saved:" in p.stdout,
           p.stderr.strip()[-200:] if p.returncode else "")
    p = ctl("sources")
    R.true("`sources` lists both, logins present", f"source {SOURCE}" in p.stdout and f"store  {STORE}" in p.stdout
           and "MISSING" not in p.stdout, " | ".join(ln.split()[1] for ln in p.stdout.splitlines() if ln.strip()))
    stored = json.loads(bao_root("kv", "get", "-mount=kv", "-format=json", f"playground/sources/{SOURCE}"))
    R.true("the password is in OpenBao", stored["data"]["data"]["password"] == pw)   # never print it
    mirror = kube.kubectl("-n", "data", "get", "configmap", "outside-sources", "-o", "jsonpath={.data.registry}").stdout
    R.true("the platform's registry ConfigMap has no secrets", pw not in mirror and keys["secret_access_key"] not in mirror)


# --- 2. MCP into jaco's notebook server --------------------------------------------------

KERNEL_CODE = f"""
import json, duckdb, psycopg
from playground_helpers import clear_cache, list_sources, list_stores, s3_setup, source_creds, store_path
clear_cache()
out = {{"sources": list_sources(), "stores": list_stores()}}
with psycopg.connect(source_creds("{SOURCE}").dsn) as c:
    out["user"], out["rows"] = c.execute("SELECT current_user, count(*) FROM {fixture.TABLE}").fetchone()
    try:
        c.execute("CREATE TABLE m9_should_fail (i int)"); out["write"] = "allowed"
    except psycopg.errors.InsufficientPrivilege:
        out["write"] = "denied"
con = duckdb.connect()
s3_setup(con)
s3_setup(con, store="{STORE}")
out["store_rows"] = con.sql(f"SELECT count(*) FROM '{{store_path('{STORE}', 'things.parquet')}}'").fetchone()[0]
own = "s3://user-{USER}/m9-check.parquet"
con.execute(f"COPY (SELECT 1 AS i) TO '{{own}}' (FORMAT parquet)")
out["own_buckets_rows"] = con.sql(f"SELECT count(*) FROM '{{own}}'").fetchone()[0]
from playground_helpers import s3_filesystem
s3_filesystem().rm(own.removeprefix("s3://"))
import urllib.request
proxy = urllib.request.ProxyHandler({{"https": "http://egress-proxy.local-infra.svc:3128"}})
try:
    urllib.request.build_opener(proxy).open("https://example.com/", timeout=10); out["unlisted_host"] = "allowed"
except Exception as e:
    out["unlisted_host"] = "refused" if "403" in str(e) else str(e)[:80]
print("M9RESULT " + json.dumps(out))
"""


def hub_token(s) -> str:
    r = hub_api(s, "POST", f"/users/{USER}/tokens", json={
        "note": "m9 check", "expires_in": 3600, "scopes": [f"access:servers!user={USER}"]})
    r.raise_for_status()
    return r.json()["token"]


def step2_jupyter_mcp(s, token: str) -> None:
    R.section(f"2. MCP into {USER}'s notebook server (playground-jupyter), as Claude Code would")
    m = MCP(web.url("hub", f"/user/{USER}/mcp"), token)
    m.initialize()
    R.ok(f"initialize: {m.server_info.get('name')} {m.server_info.get('version', '')}")
    tools = m.tools()
    R.true("tools to read, edit and run notebooks and code", {"execute_code", "use_notebook", "insert_cell",
                                                             "read_notebook", "list_files"} <= set(tools),
           f"{len(tools)} tools")
    m.call("use_notebook", notebook_name="m9-check", notebook_path="m9-check.ipynb", mode="create")
    try:
        text = m.call("execute_code", code=KERNEL_CODE, timeout=180)
        line = next((ln for ln in text.splitlines() if "M9RESULT " in ln), "")
        if not line:
            R.bad(f"kernel output: {text[-400:]}")
            return
        res = json.loads(line.split("M9RESULT ", 1)[1].rstrip("\\n'\""))
        R.true("list_sources() / list_stores() include the new ones", SOURCE in res["sources"] and STORE in res["stores"],
               f"{res['sources']}, {res['stores']}")
        R.true(f'source_creds("{SOURCE}") reads the database', res["rows"] == fixture.ROWS,
               f"as {res['user']}, {res['rows']} rows")
        R.expect("writing with that login", "denied", res["write"])
        R.true(f's3_setup(con, store="{STORE}") reads the bucket through the proxy', res["store_rows"] > 0,
               f"{res['store_rows']} rows")
        R.true("the platform's own buckets still work on the same connection", res["own_buckets_rows"] > 0)
        R.expect("an unregistered host through the proxy", "refused", res["unlisted_host"])
    finally:
        try:
            m.call("unuse_notebook", notebook_name="m9-check")
        except MCPError:
            pass
        kube.kubectl("-n", "data", "exec", f"jupyter-{USER}", "--", "rm", "-f", "/home/jovyan/m9-check.ipynb",
                     check=False)


# --- 3. apps ------------------------------------------------------------------------

def step3_apps() -> None:
    R.section("3. Apps read registered sources")
    code = (f"from playground_helpers import list_sources, source_creds\n"
            f"try:\n    print('listed' if '{SOURCE}' in list_sources() else 'missing')\nexcept Exception as e:\n    print('denied' if 'denied' in str(e) else e)\n"
            f"try:\n    source_creds('{SOURCE}'); print('read')\nexcept Exception as e:\n    print('denied' if 'denied' in str(e) else e)\n"
            f"import fsspec\n"
            f"try:\n    fsspec.filesystem('playground').ls('user-{USER}'); print('own-bucket-read')\nexcept Exception:\n    print('own-bucket-refused')\n")
    p = kube.kubectl("-n", "data", "exec", "-i", "deploy/marimo-apps", "-c", "marimo", "--", "python", "-",
                     input=code, check=False)
    R.expect("the app server listing / reading a source / a person's bucket", ["listed", "read", "own-bucket-refused"],
             p.stdout.split())


# --- 4. marimo MCP --------------------------------------------------------------------

def step4_marimo_mcp(s, token: str) -> None:
    R.section("4. marimo's MCP endpoint (playground-marimo)")
    s.get(web.url("hub", f"/user/{USER}/marimo/"), timeout=180)     # starts marimo if it isn't running
    m = MCP(web.url("hub", f"/user/{USER}/marimo/mcp/server"), token)
    m.initialize()
    R.ok(f"initialize: {m.server_info.get('name')} {m.server_info.get('version', '')}")
    tools = m.tools()
    R.true("tools: list the open notebooks and run code in their kernels",
           {"list_sessions", "execute_code"} <= set(tools), ", ".join(tools))
    R.true("list_sessions answers", m.call("list_sessions") is not None)


# --- 5. PDF ---------------------------------------------------------------------------

PDF_NOTEBOOK = '''import marimo
app = marimo.App()

@app.cell
def _():
    import marimo as mo
    mo.md("# m9 check\\n\\nA notebook exported to PDF.")
    return

if __name__ == "__main__":
    app.run()
'''


def step5_pdf() -> None:
    R.section("5. marimo PDF export (Playwright and Chromium in the image)")
    p = kube.kubectl("-n", "data", "exec", "-i", f"jupyter-{USER}", "--", "bash", "-c",
                     "cat > /tmp/m9-pdf.py && cd /tmp && timeout 300 marimo export pdf m9-pdf.py -o m9.pdf >/tmp/m9-pdf.log 2>&1;"
                     " head -c 5 m9.pdf; echo; stat -c %s m9.pdf; tail -3 /tmp/m9-pdf.log; rm -f m9.pdf m9-pdf.py",
                     input=PDF_NOTEBOOK, check=False, timeout=400)
    lines = p.stdout.splitlines()
    R.true("marimo export pdf writes a PDF", bool(lines) and lines[0].startswith("%PDF"),
           f"{lines[1]} bytes" if len(lines) > 1 and lines[0].startswith("%PDF") else p.stdout[-300:])


def main() -> int:
    keep = "--keep" in sys.argv
    fixtures = R.run("in-cluster fixtures", make_fixtures)
    if not fixtures:
        return 1
    s = web.session()
    try:
        R.run("register", lambda: step1_register(*fixtures))
        web.hub_login(s, USER, PASSWORD)
        pod_image = kube.kubectl("-n", "data", "get", "pod", f"jupyter-{USER}", "-o",
                                 "jsonpath={.spec.containers[0].image}", check=False).stdout.strip()
        if pod_image != notebook_image():
            R.run(f"restart {USER}'s server on the current notebook image", lambda: fresh_server(s))
        token = hub_token(s)
        R.run("jupyter mcp", lambda: step2_jupyter_mcp(s, token))
        R.run("apps", step3_apps)
        R.run("marimo mcp", lambda: step4_marimo_mcp(s, token))
        R.run("pdf", step5_pdf)
    finally:
        try:   # the check's own hub tokens
            for t in hub_api(s, "GET", f"/users/{USER}/tokens").json().get("api_tokens", []):
                if t.get("note") == "m9 check":
                    hub_api(s, "DELETE", f"/users/{USER}/tokens/{t['id']}")
        except Exception:  # noqa: BLE001 - best effort; they expire in an hour anyway
            pass
        if not keep:
            R.section("Cleanup")
            for kind, name in (("source", SOURCE), ("store", STORE)):
                p = ctl(f"remove-{kind}", name)
                R.true(f"remove-{kind} {name}", p.returncode == 0, p.stderr.strip()[-200:])
            drop_fixtures()
            R.ok("fixture database, login and bucket dropped")
    print()
    print("MILESTONE 9: all checks passed" if R.failed == 0 else f"MILESTONE 9: {R.failed} checks FAILED")
    return 1 if R.failed else 0


if __name__ == "__main__":
    sys.exit(main())
