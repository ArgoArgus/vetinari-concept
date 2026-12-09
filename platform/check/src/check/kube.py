"""kubectl against the demo cluster only (the repo's own kubeconfig)."""

from __future__ import annotations

import json
import os
import subprocess

from .web import ROOT

ENV = dict(os.environ, KUBECONFIG=str(ROOT / ".kube" / "config"))


def kubectl(*args: str, input: str | None = None, check: bool = True, timeout: int = 600) -> subprocess.CompletedProcess:
    p = subprocess.run(["kubectl", *args], input=input, capture_output=True, text=True, env=ENV, timeout=timeout)
    if check and p.returncode != 0:
        raise RuntimeError(f"kubectl {' '.join(args[:4])}: {p.stderr.strip()[-400:]}")
    return p


def exec_python(namespace: str, pod: str, code: str, container: str | None = None, timeout: int = 600) -> subprocess.CompletedProcess:
    """Run Python (from stdin) inside an existing pod, with that pod's environment."""
    args = ["-n", namespace, "exec", "-i", pod]
    if container:
        args += ["-c", container]
    return kubectl(*args, "--", "python", "-", input=code, check=False, timeout=timeout)


def run_pod(namespace: str, name: str, code: str, image: str = "python:3.13.16-slim-trixie",
            labels: dict | None = None, env: dict | None = None, input: str | None = None) -> str:
    """A throwaway pod running `python -c code`; returns its last output line.
    `input` goes to its stdin (for secrets: never in the pod spec)."""
    kubectl("-n", namespace, "delete", "pod", name, "--ignore-not-found", "--wait=true", check=False)
    container = {"name": "c", "image": image, "command": ["python", "-c", code], "stdin": True, "stdinOnce": True,
                 "env": [{"name": k, "value": v} for k, v in (env or {}).items()]}
    overrides = {"metadata": {"labels": labels or {}}, "spec": {"containers": [container]}}
    p = kubectl("-n", namespace, "run", name, "--rm", "-i", "--restart=Never", "--quiet", f"--image={image}",
                f"--overrides={json.dumps(overrides)}", "--pod-running-timeout=5m", input=input or "", check=False)
    lines = [line for line in p.stdout.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def bao_root(*args: str, input: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    """The bao CLI inside the OpenBao pod, as root (token from the Secret openbao-root, DEMO ONLY)."""
    import base64
    tok = base64.b64decode(kubectl("-n", "vetinari", "get", "secret", "openbao-root",
                                   "-o", "jsonpath={.data.token}").stdout).decode()
    return kubectl("-n", "vetinari", "exec", "-i", "openbao-0", "--", "env", "BAO_ADDR=http://127.0.0.1:8200",
                   f"BAO_TOKEN={tok}", "bao", *args, input=input, check=check)
