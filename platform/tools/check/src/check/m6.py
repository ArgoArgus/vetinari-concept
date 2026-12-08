"""Milestone 6 proof: pipelines.

1. The Dagster UI answers through oauth2-proxy and the `pipelines` code
   location is loaded.
2. all_assets_job materialises every daily asset (through Dagster's GraphQL
   API, signed in as jaco), on run pods in `data` as dagster-run. They read
   the warehouse, so steps 2 and 3 run only when it is registered.
3. The results, checked independently (as jaco, through Traefik): the curated
   table, owned by the pipelines role, readable but not writable by people;
   MLflow's artifacts in SeaweedFS.

Run: uv run --project platform/tools/check python -m check.m6
"""

from __future__ import annotations

import json
import sys
import time

import psycopg

from . import fixture, identity, kube, web
from .report import Report

USER, PASSWORD = "jaco", "demo"   # demo-only password
LOCATION = {"repositoryLocationName": "pipelines", "repositoryName": "__repository__"}
R = Report()


class Dagster:
    def __init__(self) -> None:
        self.s = web.session()
        web.open_protected(self.s, "dagster", USER, PASSWORD)

    def gql(self, query: str, **variables) -> dict:
        r = self.s.post(web.url("dagster", "/graphql"), json={"query": query, "variables": variables}, timeout=120)
        r.raise_for_status()
        body = r.json()
        if body.get("errors"):
            raise RuntimeError(body["errors"][0]["message"][:300])
        return body["data"]

    def location_status(self) -> str:
        data = self.gql("""{ workspaceOrError { ... on Workspace { locationEntries {
            name loadStatus locationOrLoadError { __typename ... on PythonError { message } } } } } }""")
        for e in data["workspaceOrError"]["locationEntries"]:
            if e["name"] == "pipelines":
                err = e["locationOrLoadError"]
                if err and err["__typename"] == "PythonError":
                    return "error: " + err["message"][:200]
                return e["loadStatus"]
        return "missing"

    def launch(self, job: str) -> str:
        data = self.gql("""mutation L($p: ExecutionParams!) { launchRun(executionParams: $p) {
            __typename ... on LaunchRunSuccess { run { runId } } ... on PythonError { message }
            ... on InvalidSubsetError { message } ... on RunConfigValidationInvalid { errors { message } } } }""",
                        p={"selector": {**LOCATION, "jobName": job}, "runConfigData": {}})["launchRun"]
        if data["__typename"] != "LaunchRunSuccess":
            raise RuntimeError(f"launch {job}: {json.dumps(data)[:300]}")
        return data["run"]["runId"]

    def run(self, run_id: str) -> dict:
        return self.gql("""query R($id: ID!) { runOrError(runId: $id) { ... on Run {
            runId status startTime endTime tags { key value } } } }""", id=run_id)["runOrError"]

    def failure(self, run_id: str) -> str:
        data = self.gql("""query E($id: ID!) { logsForRun(runId: $id) { ... on EventConnection { events {
            __typename ... on ExecutionStepFailureEvent { stepKey error { message } }
            ... on RunFailureEvent { message } } } } }""", id=run_id)
        msgs = [f"{e.get('stepKey', 'run')}: {(e.get('error') or {}).get('message') or e.get('message')}"
                for e in data["logsForRun"]["events"] if e["__typename"] in ("ExecutionStepFailureEvent", "RunFailureEvent")]
        return "\n".join(m.strip()[:600] for m in msgs[:3])

    def wait(self, run_id: str, timeout: int = 1800) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            run = self.run(run_id)
            if run["status"] in ("SUCCESS", "FAILURE", "CANCELED"):
                return run
            time.sleep(5)
        raise RuntimeError(f"run {run_id} still {run['status']} after {timeout}s")


def sandbox_conn():
    token = identity.bao_login(USER, PASSWORD)
    pw = identity.bao_read(token, f"db-sandbox/static-creds/{USER}").json()["data"]["password"]
    return psycopg.connect(f"host=sandbox.{web.DOMAIN} hostaddr=127.0.0.1 port=5432 dbname=sandbox user={USER} "
                           f"sslmode=verify-full sslrootcert={web.CA}", password=pw), token


def step1_ui(d: Dagster) -> None:
    R.section("1. Dagster UI (dagster.playground.localhost), behind oauth2-proxy")
    R.ok("signed in through Keycloak")
    R.expect("code location `pipelines`", "LOADED", d.location_status())


def step2_all_assets(d: Dagster) -> float:
    R.section("2. all_assets_job: every daily asset")
    started = time.time()
    run_id = d.launch("all_assets_job")
    run = d.wait(run_id)
    if not R.expect(f"run {run_id[:8]} finished", "SUCCESS", run["status"]):
        print(d.failure(run_id))
    pods = kube.kubectl("-n", "data", "get", "pods", "-l", f"dagster/run-id={run_id}",
                        "-o", "jsonpath={range .items[*]}{.spec.serviceAccountName}{\" \"}{end}", check=False).stdout.split()
    R.expect("run pod in data, as service account dagster-run", ["dagster-run"], sorted(set(pods)) or pods)
    return started


def step3_results(started: float) -> None:
    R.section("3. Results, checked from outside Dagster (as jaco)")
    conn, _ = sandbox_conn()
    with conn:
        def one(sql):
            return conn.execute(sql).fetchone()
        n, countries = one("SELECT count(*), count(DISTINCT country) FROM curated.bread_outlets")
        R.true("curated.bread_outlets (from the warehouse)", n > 0, f"{n} rows, {countries} countries")
        owners = one("SELECT string_agg(DISTINCT tableowner, ',') FROM pg_tables WHERE schemaname = 'curated' "
                     "AND tablename IN ('bread_outlets')")[0]
        R.expect("curated tables owned by the pipelines role", "pipelines", owners)
        try:
            conn.execute("INSERT INTO curated.bread_outlets (country) VALUES ('XX')")
            R.bad("jaco writing to curated should be denied")
        except psycopg.errors.InsufficientPrivilege:
            R.ok("jaco can read curated but not write it")
            conn.rollback()
    mlflow_artifacts()


def mlflow_artifacts() -> None:
    ls = kube.kubectl("-n", "data", "exec", "-i", "deploy/seaweedfs", "--", "weed", "shell",
                      input="fs.ls /buckets/mlflow-artifacts\n", check=False).stdout
    R.true("MLflow's artifacts live in the SeaweedFS bucket mlflow-artifacts", any(c.isdigit() for c in ls),
           ", ".join(ls.split())[:80])


def step3_no_writes() -> None:
    R.section("3. Curated, checked from outside Dagster (as jaco)")
    conn, _ = sandbox_conn()
    with conn:
        try:
            conn.execute("CREATE TABLE curated.m6_should_fail (i int)")
            R.bad("jaco creating a table in curated should be denied")
        except psycopg.errors.InsufficientPrivilege:
            R.ok("jaco can't create tables in curated")
            conn.rollback()
    mlflow_artifacts()


def main() -> int:
    d = R.run("sign in to Dagster through Keycloak", Dagster)
    if d is None:
        return 1
    step1_ui(d)
    if "warehouse" in fixture.registered():
        started = step2_all_assets(d)
        R.run("results", lambda: step3_results(started))
    else:
        R.section("2. all_assets_job")
        R.ok("skipped: every daily asset reads the warehouse source, which isn't registered")
        R.run("results", step3_no_writes)
    print()
    print("MILESTONE 6: all checks passed" if R.failed == 0 else f"MILESTONE 6: {R.failed} checks FAILED")
    return 1 if R.failed else 0


if __name__ == "__main__":
    sys.exit(main())
