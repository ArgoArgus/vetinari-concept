"""task check: the end-to-end proof of the Data Playground demo (README,
section "task check"). One line per check, pass or fail; exits non-zero on
any failure.

    check                      everything that is up
    check --only 2-workspace   only the checks for that layer and the ones below
    check --quick              skip the projects workflow (it rebuilds the
                               pipelines image twice, a few minutes)

Signs in as jaco (and second, for the pull request); passwords are demo-only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
import uuid

import psycopg
import requests

from . import fixture, identity, kube, web
from .report import Report

USER, OTHER, PASSWORD = "jaco", "second", "demo"   # demo-only password
LAYERS = ["0-stand-ins", "1-identity-and-storage", "2-workspace", "3-pipelines", "4-apps", "5-widgets"]
R = Report()
STARTED = time.time()

URLS = [   # (layer, host, path, expected status)
    (0, "bao", "/v1/sys/health", 200),
    (0, "s3", "/", 403),                        # SeaweedFS S3, anonymous
    (0, "mlflow", "/", 302),                    # behind oauth2-proxy (from 2-workspace)
    (1, "auth", "/realms/playground/.well-known/openid-configuration", 200),
    (2, "hub", "/hub/health", 200),
    (2, "sql", "/", 302),
    (2, "git", "/api/healthz", 200),
    (2, "home", "/", 302),                      # behind oauth2-proxy
    (3, "dagster", "/", 302),
    (4, "apps", "/", 302),
    (5, "widgets", "/", 302),                 # gallery behind oauth2-proxy
    (5, "widgets", "/embed.js", 200),          # public
    (5, "widgets", "/static/integration.html", 200),   # public: the developers' docs
]


# --- 1. URLs ----------------------------------------------------------------------

def check_urls(top: int) -> None:
    R.section(f"1. URLs through Traefik, with a valid *.{web.DOMAIN} certificate")
    for layer, host, path, want in URLS:
        if layer > top or (host == "mlflow" and top < 2):
            continue
        try:
            r = requests.get(web.url(host, path), verify=str(web.CA), allow_redirects=False, timeout=30)
            R.expect(f"https://{host}.{web.DOMAIN}{path}", want, r.status_code)
        except requests.exceptions.SSLError as e:
            R.bad(f"https://{host}.{web.DOMAIN}{path}: certificate: {e}")
    # The sandbox (port-forward, TLS) is checked in step 3.


def check_home() -> None:
    R.section(f"1b. The home page (home.{web.DOMAIN}), signed in")
    import re
    for user, admin in ((USER, True), (OTHER, False)):
        html = web.open_protected(web.session(), "home", user, PASSWORD).text
        shown = re.search(r"Signed in as <span class=\"vt-user\">([^<]*)</span>", html)
        R.expect(f"as {user}: greets them by name", user, shown and shown.group(1))
        hidden = re.search(r'<section class="admin"\s*(hidden)?\s*>', html)
        R.expect(f"as {user}: admin links {'shown' if admin else 'hidden'}", admin,
                 bool(hidden) and not hidden.group(1))
        R.true(f"as {user}: links to every tool", all(f"https://{h}.{web.DOMAIN}" in html for h in
               ("hub", "apps", "widgets", "sql", "dagster", "git", "mlflow", "auth", "bao")))


# --- 2. Identity ------------------------------------------------------------------

def check_identity() -> str | None:
    R.section(f"2. {USER}: Keycloak token, OpenBao login, own secrets only")
    token = R.run("Keycloak token (demo-check client, direct grant)",
                  lambda: identity.keycloak_token(USER, PASSWORD))
    if not token:
        return None
    R.ok("Keycloak token")
    bao = R.run("OpenBao login (jwt-playground)", lambda: identity.bao_login(USER, PASSWORD))
    if not bao:
        return None
    R.ok("OpenBao login with it (jwt-playground)")
    R.expect(f"read {USER}'s sandbox password", 200,
             identity.bao_read(bao, f"db-sandbox/static-creds/{USER}").status_code)
    R.expect(f"read {OTHER}'s sandbox password (denied)", 403,
             identity.bao_read(bao, f"db-sandbox/static-creds/{OTHER}").status_code)
    return bao


# --- 3. Sandbox -------------------------------------------------------------------

def check_sandbox(bao: str) -> None:
    R.section(f"3. Sandbox Postgres from the workstation (kubectl port-forward, TLS) as {USER}")
    pw = identity.bao_read(bao, f"db-sandbox/static-creds/{USER}").json()["data"]["password"]
    name = f"check_{uuid.uuid4().hex[:6]}"
    with psycopg.connect(web.sandbox_dsn(USER), password=pw, autocommit=True) as c:
        R.expect("connected over TLS", (USER, True),
                 (c.execute("SELECT current_user").fetchone()[0], c.pgconn.ssl_in_use))
        c.execute(f"CREATE TABLE {USER}.{name} (x int)")
        c.execute(f"INSERT INTO {USER}.{name} VALUES (1), (2)")
        n = c.execute(f"SELECT count(*) FROM {USER}.{name}").fetchone()[0]
        c.execute(f"DROP TABLE {USER}.{name}")
        R.expect(f"create, read and drop a table in {USER}", 2, n)
        c.execute("SET ROLE team_writer")
        c.execute(f"CREATE TABLE team.{name} (x int)")
        owner = c.execute(f"SELECT tableowner FROM pg_tables WHERE schemaname = 'team' AND tablename = '{name}'").fetchone()[0]
        c.execute(f"DROP TABLE team.{name}")
        c.execute("RESET ROLE")
        R.expect("SET ROLE team_writer, create a table in team", "team_writer", owner)
        try:
            c.execute(f"CREATE TABLE curated.{name} (x int)")
            c.execute(f"DROP TABLE curated.{name}")
            R.bad("writing to curated should be denied")
        except psycopg.errors.InsufficientPrivilege:
            R.ok("write to curated (denied)")


# --- 4. S3 ------------------------------------------------------------------------

def s3(keys: dict, method: str, path: str, data: str | None = None, out: str | None = None) -> subprocess.CompletedProcess:
    args = ["curl", "-sS", "-o", out or "/dev/null", "-w", "%{http_code}", "--cacert", str(web.CA),
            *web.curl_resolve(f"s3.{web.DOMAIN}"), "--aws-sigv4", "aws:amz:us-east-1:s3",
            "--user", f"{keys['access_key_id']}:{keys['secret_access_key']}", "-X", method]
    if data:
        args += ["-T", data]
    return subprocess.run([*args, web.url("s3", path)], capture_output=True, text=True)


def check_s3_from_workstation(bao: str) -> None:
    """After the in-cluster step wrote s3://user-<you>/check.parquet."""
    keys = identity.bao_read(bao, f"kv/data/playground/s3/{USER}").json()["data"]["data"]
    with tempfile.NamedTemporaryFile(suffix=".parquet") as f:
        got = s3(keys, "GET", f"/user-{USER}/check.parquet", out=f.name).stdout
        head = open(f.name, "rb").read(4)
    R.expect(f"4. read s3://user-{USER}/check.parquet from the workstation (Traefik, {USER}'s keys)", ("200", b"PAR1"),
             (got, head))
    R.expect(f"4. list user-{OTHER} from the workstation (denied)", "403", s3(keys, "GET", f"/user-{OTHER}/").stdout)


# --- 5, 7, 8: inside the cluster, with the playground helpers ----------------------

IN_CLUSTER = r"""
import json, os, pathlib, shutil, socket, subprocess, sys, time
# k3s applies network policies to a new pod's IP a second or two after it
# starts; until then other pods refuse its connections. Wait that out.
for _ in range(150):
    try:
        socket.create_connection(("seaweedfs-s3.vetinari.svc", 8333), timeout=1).close(); break
    except OSError:
        time.sleep(0.2)
# What a notebook's start hook does: the OpenBao token (from stdin; no TTY, so
# nothing is echoed) and the image's DuckDB extensions where DuckDB looks.
pathlib.Path.home().joinpath(".bao-token").write_text(sys.stdin.readline().strip())
shutil.copytree("/opt/duckdb/extensions", pathlib.Path.home() / ".duckdb" / "extensions", dirs_exist_ok=True)
out = {}
import psycopg
from playground_helpers import llm_chat, s3_setup, source_creds
import duckdb
con = s3_setup(duckdb.connect())
con.execute("COPY (SELECT range AS id, 'row ' || range AS label FROM range(100)) TO 's3://user-USER/check.parquet' (FORMAT parquet)")
out["s3_rows"] = con.sql("SELECT count(*) FROM 's3://user-USER/check.parquet'").fetchone()[0]
# Uploaded files: playground:// (pandas, no keys) for CSV and Excel, DuckDB read_xlsx.
import pandas as pd
pd.DataFrame({"region": ["North", "South"], "target": [10, 20]}).to_excel("playground://user-USER/check-upload.xlsx", index=False)
pd.DataFrame({"region": ["East"], "amount": [3]}).to_csv("playground://user-USER/check-upload.csv", index=False)
out["upload_rows"] = [len(pd.read_excel("playground://user-USER/check-upload.xlsx")),
                      len(pd.read_csv("playground://user-USER/check-upload.csv")),
                      con.sql("SELECT count(*) FROM read_xlsx('s3://user-USER/check-upload.xlsx')").fetchone()[0]]
try:
    pd.DataFrame({"x": [1]}).to_csv("playground://curated/check-upload.csv", index=False); out["upload_curated"] = "allowed"
except Exception as e:
    out["upload_curated"] = "denied" if "AccessDenied" in repr(e) or "Access Denied" in str(e) or isinstance(e, PermissionError) else repr(e)[:120]
try:
    con.sql("SELECT * FROM glob('s3://user-OTHER/*')").fetchall(); out["s3_other"] = "allowed"
except Exception as e:
    out["s3_other"] = "denied" if "403" in str(e) or "AccessDenied" in str(e) else str(e)[:120]
c = source_creds("SOURCE")
out["source_user"] = c.username
with psycopg.connect(c.dsn) as conn:
    out["rows"] = conn.execute("SELECT count(*) FROM TABLE").fetchone()[0]
    try:
        conn.execute("INSERT INTO TABLE (id, name) VALUES (0, 'x')"); out["insert"] = "allowed"
    except psycopg.errors.InsufficientPrivilege:
        out["insert"] = "denied"
reply = llm_chat([{"role": "user", "content": "Label this place with one word (station, depot, shop "
                   "or other): 'Riverside Bus Depot'"}], raw=True, max_tokens=16)
out["chat_model"] = reply.get("model")
out["chat_text"] = (reply["choices"][0]["message"]["content"] or "").strip()[:60]
p = subprocess.run(["bao", "kv", "get", "-mount=kv", "playground/anthropic"], capture_output=True, text=True,
                   env={**os.environ, "BAO_TOKEN": pathlib.Path.home().joinpath(".bao-token").read_text()})
out["anthropic"] = "denied" if "permission denied" in p.stderr else ("allowed" if p.returncode == 0 else p.stderr[-120:])
print(json.dumps(out))
"""


def notebook_image() -> str:
    for target in (("deploy", "marimo-apps"), ("pod", f"jupyter-{USER}")):
        p = kube.kubectl("-n", "vetinari", "get", *target, "-o",
                         "jsonpath={.spec.template.spec.containers[?(@.name=='marimo')].image}{.spec.containers[0].image}",
                         check=False)
        if p.returncode == 0 and p.stdout.strip():
            return p.stdout.strip()
    raise RuntimeError("no running pod with the notebook image (marimo-apps or a notebook server)")


def check_in_cluster(bao: str) -> dict:
    R.section(f"4, 5, 7, 8. Inside the cluster with playground_helpers, as {USER} (a throwaway pod on the notebook image)")
    code = (IN_CLUSTER.replace("user-USER", f"user-{USER}").replace("user-OTHER", f"user-{OTHER}")
            .replace('"SOURCE"', f'"{fixture.NAME}"').replace("TABLE", fixture.TABLE))
    # Step 5 reads an outside source: a throwaway one, registered with add-source like a real one.
    with fixture.outside_source() as src:
        if not R.true(f"5. add-source {src.name} (a throwaway database in the sandbox Postgres)",
                      src.added.returncode == 0 and "read-only: yes" in src.added.stdout,
                      (src.added.stderr or src.added.stdout).strip()[-200:]):
            return {}
        raw = kube.run_pod("vetinari", "check-helpers", code, image=notebook_image(), input=bao + "\n",
                           env={"PLAYGROUND_MODE": "notebook", "JUPYTERHUB_USER": USER,
                                "BAO_ADDR": "http://openbao.vetinari.svc:8200"})
    try:
        res = json.loads(raw)
    except ValueError:
        R.bad(f"helpers pod: {raw[:300]}")
        return {}
    R.expect(f"4. write and read s3://user-{USER}/check.parquet (DuckDB, s3_setup)", 100, res["s3_rows"])
    R.expect(f"4. list user-{OTHER} (denied)", "denied", res["s3_other"])
    R.expect(f"4. uploaded files: Excel and CSV via playground://user-{USER}/ (pandas), xlsx via DuckDB",
             [2, 1, 2], res["upload_rows"])
    R.expect("4. write into playground://curated as a person (denied)", "denied", res["upload_curated"])
    R.true(f'5. source_creds("{fixture.NAME}") returns a working login, no password typed', res["rows"] == fixture.ROWS,
           f"{res['source_user']}, {res['rows']} rows")
    R.expect("5. INSERT with it (denied)", "denied", res["insert"])
    claude = (res["chat_model"] or "").startswith("claude")
    R.true("7. chat-default answers", bool(res["chat_text"]),
           f"from {'Claude' if claude else 'the stub'} ({res['chat_model']}): {res['chat_text']!r}")
    R.expect(f"8. read kv/playground/anthropic with {USER}'s OpenBao token (denied)", "denied", res["anthropic"])
    return res


def check_pipeline_token() -> None:
    sa = kube.kubectl("-n", "vetinari", "create", "token", "dagster-run", "--duration=10m").stdout.strip()
    r = requests.post(web.url("bao", "/v1/auth/k8s-playground/login"), json={"role": "pipelines", "jwt": sa},
                      verify=str(web.CA), timeout=30)
    if r.status_code != 200:
        R.bad(f"8. pipelines login (k8s-playground): HTTP {r.status_code}")
        return
    tok = r.json()["auth"]["client_token"]
    R.expect("8. read kv/playground/anthropic with the pipelines' OpenBao token (denied)", 403,
             identity.bao_read(tok, "kv/data/playground/anthropic").status_code)


# --- 6. Dagster -------------------------------------------------------------------

def check_dagster(bao: str) -> None:
    from .m6 import Dagster
    R.section("6. Dagster: the projects code location (an asset is materialised by the workflow, 11)")
    d = Dagster()
    R.expect("code location `pipelines`", "LOADED", d.location_status())
    R.ok(f"the team's assets: {', '.join(sorted(d.assets())) or 'none yet'}")
    pw = identity.bao_read(bao, f"db-sandbox/static-creds/{USER}").json()["data"]["password"]
    with psycopg.connect(web.sandbox_dsn(USER), password=pw) as c:
        try:
            c.execute("CREATE TABLE curated.check_should_fail (i int)")
            R.bad(f"{USER} creating a table in curated should be denied")
        except psycopg.errors.InsufficientPrivilege:
            R.ok(f"{USER} can't write curated (only pipelines can)")


# --- 9. Apps ----------------------------------------------------------------------

def check_apps() -> None:
    from . import m7
    m7.R = R
    a = m7.Apps()
    m7.step2_app(a)


# --- 9b. Widgets --------------------------------------------------------------------

def check_widgets(quick: bool) -> None:
    from . import m10
    m10.R = R
    m10.run_all(quick, full=False)
    from . import m11
    m11.R = R
    m11.run_all()


# --- 10. MLflow -------------------------------------------------------------------

def check_mlflow() -> None:
    R.section("10. MLflow: runs created during this check")
    m = web.session()
    web.open_protected(m, "mlflow", USER, PASSWORD)
    # The base starts clean (no demo pipeline logs to MLflow), so the check logs its own run, as a notebook
    # would, through oauth2-proxy; the search below must find it. Deleted again at the end.
    api = web.url("mlflow", "/ajax-api/2.0/mlflow")
    exp = m.get(f"{api}/experiments/get-by-name", params={"experiment_name": "check"}, timeout=60)
    exp_id = (exp.json()["experiment"]["experiment_id"] if exp.status_code == 200 else
              m.post(f"{api}/experiments/create", json={"name": "check"}, timeout=60).json().get("experiment_id"))
    made = m.post(f"{api}/runs/create", json={"experiment_id": exp_id, "start_time": int(time.time() * 1000),
                                              "run_name": "task-check"}, timeout=60)
    run_id = made.json().get("run", {}).get("info", {}).get("run_id") if made.status_code == 200 else None
    if not R.true("log a run as a person", bool(run_id),
                  run_id[:8] if run_id else f"HTTP {made.status_code}: {made.text[:160]}"):
        return
    m.post(f"{api}/runs/log-metric", json={"run_id": run_id, "key": "check", "value": 1,
                                           "timestamp": int(time.time() * 1000)}, timeout=60)
    m.post(f"{api}/runs/update", json={"run_id": run_id, "status": "FINISHED",
                                       "end_time": int(time.time() * 1000)}, timeout=60)
    try:
        _search_runs(m)
    finally:
        m.post(f"{api}/runs/delete", json={"run_id": run_id}, timeout=60)


def _search_runs(m) -> None:
    exps = m.post(web.url("mlflow", "/ajax-api/2.0/mlflow/experiments/search"), json={"max_results": 100},
                  timeout=60).json().get("experiments", [])
    runs = m.post(web.url("mlflow", "/ajax-api/2.0/mlflow/runs/search"), timeout=60, json={
        "experiment_ids": [e["experiment_id"] for e in exps], "max_results": 50,
        "filter": f"attributes.start_time >= {int((STARTED - 5) * 1000)}"}).json().get("runs", [])
    names = {e["experiment_id"]: e["name"] for e in exps}
    found = sorted({names.get(r["info"]["experiment_id"], "?") for r in runs})
    R.true("at least one new run", len(runs) > 0, f"{len(runs)} in {', '.join(found)}")


# --- 11. Projects workflow ----------------------------------------------------------

def check_workflow() -> None:
    from . import workflow
    R.section("11. Projects workflow: template, pull request, merge, live (check.workflow)")
    workflow.R = R
    workflow.main(summary=False)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="check", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--only", choices=LAYERS, help="check this layer and the ones below it")
    p.add_argument("--quick", action="store_true", help="skip the projects workflow")
    args = p.parse_args(argv)
    top = LAYERS.index(args.only) if args.only else len(LAYERS) - 1

    R.run("urls", lambda: check_urls(top))
    if top >= 2:
        R.run("home", check_home)
    if top >= 1:
        bao = R.run("identity", check_identity)
        if bao:
            R.run("sandbox", lambda: check_sandbox(bao))
            if top >= 2:
                R.run("in-cluster", lambda: check_in_cluster(bao))
                R.run("s3 from the workstation", lambda: check_s3_from_workstation(bao))
            if top >= 3:
                R.run("pipeline token", check_pipeline_token)
                R.run("dagster", lambda: check_dagster(bao))
    if top >= 4:
        R.run("apps", check_apps)
    if top >= 5:
        R.run("widgets", lambda: check_widgets(args.quick))
    if top >= 3:
        R.run("mlflow", check_mlflow)
    if top >= 4 and not args.quick:
        R.run("workflow", check_workflow)
    print()
    took = time.time() - STARTED
    print(f"CHECK: all passed ({took / 60:.1f} min)" if R.failed == 0 else f"CHECK: {R.failed} FAILED ({took / 60:.1f} min)")
    return 1 if R.failed else 0


if __name__ == "__main__":
    sys.exit(main())
