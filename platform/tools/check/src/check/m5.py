"""Milestone 5 proof: the workspace, walkthrough steps 1 and 2.

1. jaco signs in to JupyterHub through Keycloak; a fresh server starts and its
   postStart hook exchanges the Keycloak token for an OpenBao token; the
   example marimo notebook runs in that server (warehouse read, MLflow run, LLM
   chat, sandbox and team tables, GeoParquet in user-jaco; only
   when the warehouse source is registered). Each
   result is then checked from outside the notebook, and the things jaco must
   not be able to do are tried.
2. jaco and second sign in to CloudBeaver through oauth2-proxy and query the
   sandbox with their own logins.
3. NetworkPolicies in `data`.

Run: uv run --project platform/tools/check python -m check.m5
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time

import psycopg

from . import fixture, identity, kube, parquet, web
from .report import Report

USER, OTHER, PASSWORD = "jaco", "second", "demo"   # demo-only password
R = Report()


# --- JupyterHub -------------------------------------------------------------------

def hub_api(s, method: str, path: str, **kw):
    xsrf = next((c.value for c in s.cookies if c.name == "_xsrf"), "")
    return s.request(method, web.url("hub", f"/hub/api{path}"),
                     headers={"X-XSRFToken": xsrf, "Referer": web.url("hub", "/hub/home")}, timeout=60, **kw)


def _server(s) -> dict:
    return hub_api(s, "GET", f"/users/{USER}").json().get("servers", {}).get("", {})


def _wait(s, done, what: str, tries: int = 300) -> dict:
    for _ in range(tries):
        server = _server(s)
        if done(server):
            return server
        time.sleep(3)
    raise RuntimeError(f"jaco's server: timed out waiting for {what}")


def fresh_server(s) -> bool:
    """Restart jaco's server, so the start hook (token exchange) runs now.

    Signing in starts a server by itself. Interrupting a start that is still
    pending leaves JupyterHub 5.5 stuck in "pending stop", so let any pending
    start or stop finish first, then stop, then start.
    """
    server = _wait(s, lambda x: not x.get("pending"), "a pending start or stop to finish")
    if server:
        hub_api(s, "DELETE", f"/users/{USER}/server")
        _wait(s, lambda x: not x, "the server to stop")
    r = hub_api(s, "POST", f"/users/{USER}/server")
    if r.status_code not in (201, 202):
        raise RuntimeError(f"start server: HTTP {r.status_code} {r.text[:200]}")
    _wait(s, lambda x: x.get("ready"), "the server to be ready")
    return True


IN_POD_CHECKS = r"""
import json, os, socket, subprocess
out = {}
def tcp(host, port, timeout=5):
    try:
        socket.create_connection((host, port), timeout).close(); return "open"
    except OSError:
        return "blocked"
out["internet 1.1.1.1:443"] = tcp("1.1.1.1", 443)
out["internet pypi.org:443"] = tcp("pypi.org", 443)
out["gateway"] = tcp("mlflow-gateway.local-infra.svc", 5000)
def bao(*args):
    p = subprocess.run(["bao", *args], capture_output=True, text=True)
    if p.returncode == 0: return "allowed"
    return "denied" if "permission denied" in p.stderr else "error: " + p.stderr.strip()[-200:]
out["bao read own sandbox login"] = bao("read", "-field=username", "db-sandbox/static-creds/jaco")
out["bao read second's sandbox login"] = bao("read", "db-sandbox/static-creds/second")
out["bao read second's S3 keys"] = bao("kv", "get", "-mount=kv", "playground/s3/second")
out["bao read the Anthropic key"] = bao("kv", "get", "-mount=kv", "playground/anthropic")
out["bao read second's git token"] = bao("kv", "get", "-mount=kv", "playground/git/second")
# Git: the clone made at server start, and the credential helper (token from
# OpenBao on use, none on disk).
home = os.path.expanduser("~")
def git(*args):
    return subprocess.run(["git", "-C", f"{home}/projects", *args], capture_output=True, text=True)
out["projects cloned"] = os.path.isdir(f"{home}/projects/.git")
r = git("ls-remote", "origin", "refs/heads/main")
out["git ls-remote"] = "ok" if r.returncode == 0 and r.stdout.strip() else r.stderr.strip()[-200:]
out["token on disk"] = any(os.path.exists(f"{home}/{f}") for f in (".git-credentials", ".config/git/credentials"))
import psycopg
from playground_helpers import sandbox_url, s3_setup
with psycopg.connect(sandbox_url(), autocommit=True) as c:
    try:
        c.execute("CREATE TABLE curated.m5_should_fail (x int)"); out["write to curated"] = "allowed"
    except psycopg.errors.InsufficientPrivilege:
        out["write to curated"] = "denied"
import duckdb
con = s3_setup(duckdb.connect())
try:
    con.sql("SELECT * FROM glob('s3://user-second/*')").fetchall(); out["list user-second"] = "allowed"
except Exception as e:
    out["list user-second"] = "denied" if "403" in str(e) or "AccessDenied" in str(e) else "error: " + str(e)[:200]
print(json.dumps(out))
"""


def walkthrough(pod: str) -> None:
    """Run the example notebook in jaco's server and check what it made, from outside."""
    started = time.time()
    run = kube.kubectl("-n", "data", "exec", pod, "--", "sh", "-c",
                       "cd /tmp && python /home/jovyan/examples/walkthrough.py", check=False, timeout=900)
    if not R.true("walkthrough.py (marimo notebook) ran without errors", run.returncode == 0,
                  f"{time.time() - started:.0f}s"):
        print("\n".join((run.stdout + run.stderr).strip().splitlines()[-15:]))

    R.section("   ...its results, checked from outside the notebook")
    token = identity.bao_login(USER, PASSWORD)
    pw = identity.bao_read(token, f"db-sandbox/static-creds/{USER}").json()["data"]["password"]
    conn = (f"host=sandbox.{web.DOMAIN} hostaddr=127.0.0.1 port=5432 dbname=sandbox user={USER} "
            f"sslmode=verify-full sslrootcert={web.CA}")

    def tables():
        with psycopg.connect(conn, password=pw) as c:
            return c.execute(
                "SELECT schemaname || '.' || tablename, tableowner, "
                "(xpath('/row/n/text()', query_to_xml('SELECT count(*) AS n FROM ' || schemaname || '.' || tablename, false, true, '')))[1]::text::int "
                "FROM pg_tables WHERE (schemaname, tablename) IN (('jaco', 'outlets_by_province'), ('team', 'outlets_by_country')) "
                "ORDER BY 1").fetchall()
    rows = R.run("sandbox tables", tables) or []
    R.expect("table in jaco's schema, owned by jaco", ("jaco.outlets_by_province", "jaco"),
             next(((t, o) for t, o, n in rows if t.startswith("jaco.") and n > 0), None))
    R.expect("table in the team schema, owned by team_writer", ("team.outlets_by_country", "team_writer"),
             next(((t, o) for t, o, n in rows if t.startswith("team.") and n > 0), None))

    def geoparquet():
        keys = identity.bao_read(token, f"kv/data/playground/s3/{USER}").json()["data"]["data"]
        with tempfile.NamedTemporaryFile(suffix=".parquet") as f:
            subprocess.run(["curl", "-sSf", "--cacert", str(web.CA), "--resolve", f"s3.{web.DOMAIN}:443:127.0.0.1",
                            "--aws-sigv4", "aws:amz:us-east-1:s3",
                            "--user", f"{keys['access_key_id']}:{keys['secret_access_key']}",
                            "-o", f.name, web.url("s3", f"/user-{USER}/outlets.parquet")], check=True)
            geo = parquet.geo_metadata(open(f.name, "rb").read())
            column = geo["columns"][geo["primary_column"]]
            return geo["primary_column"], column["encoding"], column.get("geometry_types"), column.get("bbox")
    gp = R.run("GeoParquet in user-jaco", geoparquet)
    if gp:
        R.true("s3://user-jaco/outlets.parquet is GeoParquet", gp[0] == "geometry" and gp[1] == "WKB",
               f"primary column {gp[0]!r}, {gp[1]}, {gp[2]}, bbox {gp[3]}")

    def mlflow_run():
        m = web.session()
        web.open_protected(m, "mlflow", USER, PASSWORD)
        exp = m.get(web.url("mlflow", "/ajax-api/2.0/mlflow/experiments/get-by-name"),
                    params={"experiment_name": f"walkthrough-{USER}"}, timeout=60).json()["experiment"]
        runs = m.post(web.url("mlflow", "/ajax-api/2.0/mlflow/runs/search"), timeout=60,
                      json={"experiment_ids": [exp["experiment_id"]], "max_results": 1,
                            "order_by": ["attributes.start_time DESC"]}).json()["runs"]
        latest = runs[0]["info"]
        metrics = {m_["key"]: m_["value"] for m_ in runs[0]["data"].get("metrics", [])}
        return latest["start_time"] / 1000 >= started - 5, metrics
    mr = R.run("MLflow run (through oauth2-proxy)", mlflow_run)
    if mr:
        R.true("MLflow has the walkthrough run, logged just now", mr[0] and mr[1].get("outlets", 0) > 0,
               f"outlets={mr[1].get('outlets', 0):.0f}, provinces={mr[1].get('provinces', 0):.0f}")


def step1_notebook() -> None:
    R.section("1. JupyterHub, as jaco")
    s = web.session()
    r = R.run("sign in through Keycloak", lambda: web.hub_login(s, USER, PASSWORD))
    if r is None:
        return
    R.true("signed in to the hub", any(c.name.startswith("jupyterhub-session") for c in s.cookies), r.url)
    if not R.run("fresh server started", lambda: fresh_server(s)):
        return
    R.ok("fresh server started and ready")
    pod = f"jupyter-{USER}"

    log = kube.kubectl("-n", "data", "exec", pod, "--", "cat", "/home/jovyan/.playground-start.log", check=False).stdout
    R.expect("postStart exchanged the Keycloak token for an OpenBao token", "OpenBao login ok",
             log.strip().splitlines()[-1] if log.strip() else "")
    lookup = kube.kubectl("-n", "data", "exec", pod, "--", "bao", "token", "lookup", "-format=json", check=False)
    data = json.loads(lookup.stdout or "{}").get("data", {})
    R.expect("OpenBao token: jwt-playground, user policies", ("jwt-playground-jaco", ["playground-sources", "playground-user"]),
             (data.get("display_name"), sorted(data.get("identity_policies") or [])))
    spec = kube.kubectl("-n", "data", "get", "pod", pod, "-o", "json").stdout
    R.true("the pod has no OpenBao token in its spec (only the Keycloak token, for the exchange)",
           "hvs." not in spec and "s." + data.get("accessor", "x") not in spec)

    lab = s.get(web.url("hub", f"/user/{USER}/lab"), timeout=120)
    R.expect("JupyterLab opens", 200, lab.status_code)
    marimo = s.get(web.url("hub", f"/user/{USER}/marimo/"), timeout=180)
    R.true("marimo opens inside the server (marimo-jupyter-extension)",
           marimo.status_code == 200 and "marimo" in marimo.text.lower(), f"HTTP {marimo.status_code}")

    if "warehouse" in fixture.registered():
        walkthrough(pod)
    else:
        R.ok("walkthrough.py: skipped (it reads the warehouse source, which isn't registered)")

    R.section("   ...and what jaco's notebook must not do")
    res = kube.exec_python("data", pod, IN_POD_CHECKS, timeout=180)
    try:
        out = json.loads(res.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        R.bad(f"in-pod checks: {res.stderr.strip()[-300:]}")
        return
    R.expect("bao read own sandbox login", "allowed", out["bao read own sandbox login"])
    for key in ["bao read second's sandbox login", "bao read second's S3 keys", "bao read the Anthropic key",
                "bao read second's git token", "write to curated", "list user-second"]:
        R.expect(key, "denied", out[key])
    R.true("~/projects is a clone of playground/projects (made at server start)", out["projects cloned"])
    R.expect("git talks to Gitea with the token from OpenBao", "ok", out["git ls-remote"])
    R.expect("no git token stored in the home volume", False, out["token on disk"])
    R.expect("notebook reaches the LLM gateway", "open", out["gateway"])
    R.expect("notebook can't reach the internet (1.1.1.1:443)", "blocked", out["internet 1.1.1.1:443"])
    R.expect("notebook can't reach the internet (pypi.org:443)", "blocked", out["internet pypi.org:443"])


# --- CloudBeaver -------------------------------------------------------------------

def cloudbeaver(user: str):
    s = web.session()
    web.open_protected(s, "sql", user, PASSWORD)

    def q(query, **variables):
        r = s.post(web.url("sql", "/api/gql"), json={"query": query, "variables": variables}, timeout=60).json()
        if r.get("errors"):
            raise RuntimeError(r["errors"][0]["message"].strip().splitlines()[-1][:200])
        return r["data"]

    q('mutation { openSession(defaultLocale: "en") { valid } }')
    # Signing in re-applies the user's teams (from X-Auth-Request-Groups),
    # which refreshes that user's sessions and drops their open connections a
    # moment later. A browser signs in long before anyone connects; a script
    # has to wait for it.
    time.sleep(3)
    return s, q


def cb_sql(q, sql: str):
    ctx = q('mutation { sqlContextCreate(projectId: "g_GlobalConfiguration", connectionId: "sandbox") { id } }')
    task = q('mutation x($ctx: ID!, $sql: String!) { asyncSqlExecuteQuery(projectId: "g_GlobalConfiguration", '
             'connectionId: "sandbox", contextId: $ctx, sql: $sql) { id } }',
             ctx=ctx["sqlContextCreate"]["id"], sql=sql)["asyncSqlExecuteQuery"]["id"]
    for _ in range(60):
        info = q('mutation i($id: String!) { asyncTaskInfo(id: $id, removeOnFinish: false) '
                 '{ running error { message } } }', id=task)["asyncTaskInfo"]
        if not info["running"]:
            break
        time.sleep(1)
    if info.get("error"):
        raise RuntimeError(" ".join(info["error"]["message"].split())[:300])
    res = q('mutation r($id: ID!) { asyncSqlExecuteResults(taskId: $id) { results { resultSet { rows } } } }', id=task)
    return res["asyncSqlExecuteResults"]["results"][0]["resultSet"]["rows"]


def step2_cloudbeaver() -> None:
    R.section("2. CloudBeaver (sql.playground.localhost), behind oauth2-proxy")
    for user, admin in ((USER, True), (OTHER, False)):
        got = R.run(f"{user}: sign in through Keycloak", lambda: cloudbeaver(user))
        if got is None:
            continue
        _, q = got
        me = q("query { activeUser { userId teams { teamId } } }")["activeUser"]
        teams = sorted(t["teamId"] for t in me["teams"])
        R.expect(f"{user}: signed in to CloudBeaver as themselves", user, me["userId"])
        R.expect(f"{user}: CloudBeaver admin (Keycloak group playground-admins)", admin, "playground-admins" in teams)
        conns = [c["id"] for c in q("query { userConnections { id } }")["userConnections"]]
        R.expect(f"{user}: sees the shared Sandbox connection", True, "sandbox" in conns)

        pw = identity.bao_read(identity.bao_login(user, PASSWORD), f"db-sandbox/static-creds/{user}").json()["data"]["password"]
        q('mutation c($cred: Object) { initConnection(id: "sandbox", projectId: "g_GlobalConfiguration", '
          'credentials: $cred, saveCredentials: false) { connected } }', cred={"userName": user, "userPassword": pw})
        rows = R.run(f"{user}: query the sandbox", lambda: cb_sql(
            q, "SELECT current_user, has_schema_privilege('team', 'USAGE')"))
        if rows:
            R.true(f"{user}: query the sandbox as their own role, with the team schema",
                   rows[0][0] == user and str(rows[0][1]).lower() in ("true", "t"),
                   f"current_user={rows[0][0]}, team usage={rows[0][1]}")
        if user == OTHER:
            try:
                cb_sql(q, f"SELECT * FROM {USER}.outlets_by_province")
                R.bad(f"{user}: reading jaco's schema should be denied")
            except RuntimeError as e:
                R.true(f"{user}: reading jaco's schema is denied", "permission denied" in str(e),
                       str(e)[str(e).find("ERROR"):][:70])


# --- NetworkPolicies ---------------------------------------------------------------

NETCHECK = r"""
import json, socket, time
# A new pod: wait for DNS, then a little longer for its NetworkPolicies to be
# programmed, so the results describe the policies rather than pod start-up.
for _ in range(30):
    try:
        socket.getaddrinfo("kubernetes.default.svc", 443); break
    except OSError:
        time.sleep(1)
time.sleep(5)
def tcp(host, port):
    try:
        socket.create_connection((host, port), 5).close(); return "open"
    except OSError:
        return "blocked"
print(json.dumps({
    "sandbox": tcp("sandbox-rw.data.svc", 5432),
    "seaweedfs": tcp("seaweedfs-s3.data.svc", 8333),
    "gateway": tcp("mlflow-gateway.local-infra.svc", 5000),
    "cloudbeaver": tcp("cloudbeaver.data.svc", 8978),
    "keycloak": tcp("keycloak.data.svc", 8080),
    "notebook": tcp("JUPYTER_IP", 8888),
    "internet": tcp("1.1.1.1", 443),
}))
"""


def step3_networkpolicies() -> None:
    R.section("3. NetworkPolicies in data (from a plain pod in data)")
    ip = kube.kubectl("-n", "data", "get", "pod", f"jupyter-{USER}", "-o", "jsonpath={.status.podIP}").stdout
    out = kube.run_pod("data", "m5-netcheck", NETCHECK.replace("JUPYTER_IP", ip))
    try:
        res = json.loads(out)
    except ValueError:
        R.bad(f"netcheck pod: {out[:200]}")
        return
    for target, want in [("sandbox", "open"), ("seaweedfs", "open"), ("gateway", "open"),
                         ("cloudbeaver", "blocked"), ("keycloak", "blocked"), ("notebook", "blocked"),
                         ("internet", "blocked")]:
        R.expect(f"{target}", want, res[target])
    status = kube.kubectl("-n", "data", "get", "cluster", "sandbox", "-o", "jsonpath={.status.phase}").stdout
    R.expect("CNPG still manages the sandbox", "Cluster in healthy state", status)


def main() -> int:
    step1_notebook()
    step2_cloudbeaver()
    step3_networkpolicies()
    print()
    print("MILESTONE 5: all checks passed" if R.failed == 0 else f"MILESTONE 5: {R.failed} checks FAILED")
    return 1 if R.failed else 0


if __name__ == "__main__":
    sys.exit(main())
