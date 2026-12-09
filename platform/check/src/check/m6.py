"""Milestone 6 proof: pipelines.

1. The Dagster UI answers through oauth2-proxy and the `pipelines` code
   location is loaded (with the team's assets: none in a clean install).
2. Curated, checked from outside Dagster (as jaco): people can't write it;
   MLflow's artifacts live in SeaweedFS.

That an asset materialises on a run pod as dagster-run and writes curated is
proven by the projects workflow (check.workflow), with an asset it deploys
from the template and removes again.

Run: uv run --project platform/check python -m check.m6
"""

from __future__ import annotations

import json
import sys
import time

import psycopg

from . import identity, kube, web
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

    def launch(self, job: str, assets: list[str] | None = None) -> str:
        """Launch a job; with `assets`, materialise those asset keys (job "__ASSET_JOB")."""
        selector = {**LOCATION, "jobName": job}
        if assets:
            selector["assetSelection"] = [{"path": a.split("/")} for a in assets]
        data = self.gql("""mutation L($p: ExecutionParams!) { launchRun(executionParams: $p) {
            __typename ... on LaunchRunSuccess { run { runId } } ... on PythonError { message }
            ... on InvalidSubsetError { message } ... on RunConfigValidationInvalid { errors { message } } } }""",
                        p={"selector": selector, "runConfigData": {}})["launchRun"]
        if data["__typename"] != "LaunchRunSuccess":
            raise RuntimeError(f"launch {job}: {json.dumps(data)[:300]}")
        return data["run"]["runId"]

    def materialise(self, *assets: str) -> str:
        return self.launch("__ASSET_JOB", list(assets))

    def run_pods(self, run_id: str) -> list[str]:
        """The service accounts of the run's pods (still there right after it ends)."""
        out = kube.kubectl("-n", "vetinari", "get", "pods", "-l", f"dagster/run-id={run_id}", "-o",
                           "jsonpath={range .items[*]}{.spec.serviceAccountName}{\" \"}{end}", check=False).stdout
        return sorted(set(out.split()))

    def assets(self) -> set[str]:
        return {"/".join(a["assetKey"]["path"]) for a in self.gql("{ assetNodes { assetKey { path } } }")["assetNodes"]}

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
    return psycopg.connect(web.sandbox_dsn(USER), password=pw), token


def step1_ui(d: Dagster) -> None:
    R.section(f"1. Dagster UI (dagster.{web.DOMAIN}), behind oauth2-proxy")
    R.ok("signed in through Keycloak")
    R.expect("code location `pipelines`", "LOADED", d.location_status())
    assets = sorted(d.assets())
    R.ok(f"the team's assets: {', '.join(assets) or 'none yet'}")


def mlflow_artifacts() -> None:
    ls = kube.kubectl("-n", "vetinari", "exec", "-i", "deploy/seaweedfs", "--", "weed", "shell",
                      input="fs.ls /buckets/mlflow-artifacts\n", check=False).stdout
    R.true("MLflow's artifacts live in the SeaweedFS bucket mlflow-artifacts", any(c.isdigit() for c in ls),
           ", ".join(ls.split())[:80])


def step2_no_writes() -> None:
    R.section("2. Curated, checked from outside Dagster (as jaco)")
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
    R.run("curated", step2_no_writes)
    print()
    print("MILESTONE 6: all checks passed" if R.failed == 0 else f"MILESTONE 6: {R.failed} checks FAILED")
    return 1 if R.failed else 0


if __name__ == "__main__":
    sys.exit(main())
