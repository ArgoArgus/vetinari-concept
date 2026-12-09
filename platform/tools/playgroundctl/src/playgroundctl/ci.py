"""playgroundctl bootstrap-ci: CI for the projects repository, in the cluster.

On every merge to main that touches the pipelines, Gitea Actions runs the
workflow .gitea/workflows/pipelines-image.yaml on the platform's runner
(act_runner, label `vetinari`), which builds the pipelines image with BuildKit,
pushes it and restarts Dagster's code server (charts/vetinari-pipelines).

This sets up Gitea's side, idempotently:
  - Actions on for playground/projects;
  - the repository's variables the workflow reads (images, BuildKit address);
  - the runner's registration token, in the Secret act-runner-token;
  - the workflow file on main, if it isn't there yet (from projects/).

    playgroundctl bootstrap-ci --base-image REF --image REPO --buildkit tcp://buildkitd:1234 [--insecure]
"""

from __future__ import annotations

import argparse

from . import backends as b
from . import widgets
from .cli import ORG, REPO, gitea_password
from .widgets import say

TOKEN_SECRET = "act-runner-token"
WORKFLOW = ".gitea/workflows/pipelines-image.yaml"


def set_variable(password: str, name: str, value: str) -> None:
    path = f"/repos/{ORG}/{REPO}/actions/variables/{name}"
    status, _ = b.gitea_api("GET", path, password=password, ok=())
    if status == 200:
        b.gitea_api("PUT", path, {"name": name, "value": value}, password=password)
    else:
        b.gitea_api("POST", path, {"value": value}, password=password)


def runner_token() -> None:
    if b.run(["kubectl", "-n", "vetinari", "get", "secret", TOKEN_SECRET], check=False).returncode == 0:
        say(f"runner token: in Secret {TOKEN_SECRET}")
        return
    token = b.gitea_cli("actions", "generate-runner-token").stdout.strip()
    b.run(["kubectl", "-n", "vetinari", "create", "secret", "generic", TOKEN_SECRET,
           "--from-file=token=/dev/stdin"], stdin=token)
    b.run(["kubectl", "-n", "vetinari", "label", "secret", TOKEN_SECRET, "app.kubernetes.io/part-of=vetinari"])
    say(f"runner token: made, in Secret {TOKEN_SECRET}")


def cmd_bootstrap_ci(a: argparse.Namespace) -> None:
    if not b.gitea_deployed():
        raise b.CommandError("Gitea isn't ready yet")
    password = gitea_password()
    b.gitea_api("PATCH", f"/repos/{ORG}/{REPO}", {"has_actions": True}, password=password)
    say(f"{ORG}/{REPO}: Actions on")
    for name, value in {"PIPELINE_BASE_IMAGE": a.base_image, "PIPELINES_IMAGE": a.image,
                        "BUILDKIT_ADDR": a.buildkit, "REGISTRY_INSECURE": "true" if a.insecure else "false"}.items():
        set_variable(password, name, value)
        say(f"variable {name}: {value}")
    runner_token()
    widgets.cmd_publish_projects(argparse.Namespace(paths=[WORKFLOW]))


def add_parsers(sub: argparse._SubParsersAction) -> None:
    sp = sub.add_parser("bootstrap-ci", help="Gitea Actions for the projects repository (runner token, variables, workflow)")
    sp.add_argument("--base-image", required=True, help="the pipeline base image, as BuildKit pulls it")
    sp.add_argument("--image", required=True, help="the pipelines image repository, as BuildKit pushes it")
    sp.add_argument("--buildkit", required=True, help="BuildKit's address, e.g. tcp://buildkitd:1234")
    sp.add_argument("--insecure", action="store_true", help="the registry is plain HTTP")
    sp.set_defaults(fn=cmd_bootstrap_ci)
