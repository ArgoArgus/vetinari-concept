"""Who is calling, and their OpenBao token.

Three modes, detected automatically:

- notebook: ~/.bao-token exists (JupyterHub's postStart hook wrote it by
  exchanging the person's Keycloak token at auth/jwt-playground)
- pipeline: running as service account data/dagster-run (Kubernetes auth,
  role `pipelines`)
- app: running as service account data/marimo-apps (Kubernetes auth, role
  `apps`)
- widget: running as service account data/widgets, the widget server
  (Kubernetes auth, role `widgets`)

Each mode reads a different set of paths; OpenBao's policies decide what is
allowed, this module only knows where to look.
"""

from __future__ import annotations

import base64
import json
import os
import threading
import time
from dataclasses import dataclass

import requests

from . import _config


class PlaygroundError(RuntimeError):
    """Something the caller can fix: a missing login, a denied path, a bad name."""


@dataclass(frozen=True)
class Identity:
    mode: str              # notebook | pipeline | app | widget
    name: str              # person's username, or the service's name
    sandbox_role: str      # the static role in db-sandbox
    s3_kv_path: str        # KV v2 path (without kv/data/) holding S3 keys


SERVICE_ACCOUNTS = {
    # service account -> (mode, OpenBao k8s role, sandbox static role, S3 KV path)
    "dagster-run": ("pipeline", "pipelines", "pipelines", "playground/services/s3/pipelines"),
    "marimo-apps": ("app", "apps", "apps_reader", "playground/services/s3/apps"),
    "widgets": ("widget", "widgets", "widgets_reader", "playground/services/s3/widgets"),
}
MODES = ("notebook", "pipeline", "app", "widget")
# Set by run_as_app() for the app it runs: in a notebook, the helpers then behave as on the app server (mode()
# says "app"; the sandbox is read as app_view; own buckets are curated and team; no writes to team), while the
# credentials stay the person's own. Sources and stores work, as on the app server.
AS_APP_ENV = "PLAYGROUND_AS_APP"
APP_BUCKETS = ("curated", "team")

_lock = threading.Lock()
_token: tuple[str, float] | None = None   # (token, expires_at) for pipeline/app logins


def service_account() -> str | None:
    """The pod's service account name, from its projected token's `sub` claim."""
    path = _config.sa_token_file()
    try:
        jwt = path.read_text().strip()
    except OSError:
        return None
    try:
        payload = jwt.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        return None
    sub = claims.get("sub", "")  # system:serviceaccount:<namespace>:<name>
    return sub.rsplit(":", 1)[-1] if sub.startswith("system:serviceaccount:") else None


def as_app() -> bool:
    """True inside run_as_app(): notebook code running as the app server would run it."""
    return os.environ.get(AS_APP_ENV) == "1" and _runtime_mode() == "notebook"


def mode() -> str:
    """notebook, pipeline, app or widget. PLAYGROUND_MODE overrides detection. Inside run_as_app(): app."""
    return "app" if as_app() else _runtime_mode()


def _runtime_mode() -> str:
    """Where the code runs, which decides whose credentials it uses."""
    forced = os.environ.get("PLAYGROUND_MODE")
    if forced:
        if forced not in MODES:
            raise PlaygroundError(f"PLAYGROUND_MODE must be one of {', '.join(MODES)}, not {forced!r}")
        return forced
    if _config.bao_token_file().exists():
        return "notebook"
    sa = service_account()
    if sa in SERVICE_ACCOUNTS:
        return SERVICE_ACCOUNTS[sa][0]
    raise PlaygroundError(
        "Can't tell where this code runs: no ~/.bao-token (notebook) and the service "
        f"account is {sa or 'unknown'!r}, not dagster-run (pipeline), marimo-apps (app) or "
        "widgets (widget). "
        "In a notebook, restart your server from the JupyterHub control panel to log in again.")


def identity() -> Identity:
    m = _runtime_mode()
    if m == "notebook":
        user = os.environ.get("JUPYTERHUB_USER") or os.environ.get("PLAYGROUND_USER")
        if not user:
            raise PlaygroundError("JUPYTERHUB_USER is not set; can't tell whose credentials to read.")
        return Identity("notebook", user, user, f"playground/s3/{user}")
    for sa, (sa_mode, _role, db_role, kv) in SERVICE_ACCOUNTS.items():
        if sa_mode == m:
            return Identity(m, sa, db_role, kv)
    raise AssertionError(m)


def _k8s_login(role: str) -> tuple[str, float]:
    jwt = _config.sa_token_file().read_text().strip()
    r = requests.post(f"{_config.bao_addr()}/v1/auth/{_config.k8s_auth_mount()}/login",
                      json={"role": role, "jwt": jwt}, timeout=15)
    if r.status_code != 200:
        raise PlaygroundError(f"OpenBao Kubernetes login as role {role!r} failed: HTTP {r.status_code}")
    auth = r.json()["auth"]
    return auth["client_token"], time.time() + auth.get("lease_duration", 3600)


def token() -> str:
    """The caller's OpenBao token, logging in again shortly before it expires."""
    global _token
    m = _runtime_mode()       # inside run_as_app() too: the notebook's own login
    if m == "notebook":
        t = _config.bao_token_file().read_text().strip()
        if not t:
            raise PlaygroundError("~/.bao-token is empty; restart your server to log in to OpenBao again.")
        return t
    with _lock:
        if _token is None or _token[1] - time.time() < 120:
            sa_role = next(role for (sa_mode, role, _db, _kv) in SERVICE_ACCOUNTS.values() if sa_mode == m)
            _token = _k8s_login(sa_role)
        return _token[0]


def _denied(path: str) -> str:
    """Why OpenBao refused, worded for where the code runs."""
    try:
        m = mode()
    except PlaygroundError:
        m = None
    if m == "app":
        return (f"OpenBao denied {path}: apps can't read it. An app reads sources, stores, and the curated and "
                "team schemas and buckets, with the app server's own login; not anyone's own schema or bucket.")
    if m == "widget":
        return (f"OpenBao denied {path}: widgets can't read it. A widget reads sources, stores and curated "
                "(not team, nor anyone's own schema or bucket).")
    if m == "pipeline":
        return (f"OpenBao denied {path}: pipelines can't read it. A pipeline reads sources, stores, team and "
                "curated, and writes curated.")
    return (f"OpenBao denied {path}. Your login may have expired (it lasts 12 hours: restart your server "
            "from the JupyterHub control panel), or you aren't allowed to read it.")


def read(path: str) -> dict:
    """GET /v1/<path> with the caller's token; the full response body."""
    r = requests.get(f"{_config.bao_addr()}/v1/{path}",
                     headers={"X-Vault-Token": token()}, timeout=15)
    if r.status_code == 403:
        raise PlaygroundError(_denied(path))
    if r.status_code == 404:
        raise PlaygroundError(f"OpenBao has nothing at {path}.")
    if r.status_code != 200:
        raise PlaygroundError(f"OpenBao read of {path} failed: HTTP {r.status_code}")
    return r.json()


def list_keys(path: str) -> list[str]:
    """LIST /v1/<path> (a KV metadata folder): the names in it, or [] if none."""
    r = requests.request("LIST", f"{_config.bao_addr()}/v1/{path}",
                         headers={"X-Vault-Token": token()}, timeout=15)
    if r.status_code == 404:
        return []
    if r.status_code == 403:
        raise PlaygroundError(f"OpenBao denied listing {path}: this identity can't see registered sources.")
    if r.status_code != 200:
        raise PlaygroundError(f"OpenBao list of {path} failed: HTTP {r.status_code}")
    return list(r.json()["data"]["keys"])


def reset() -> None:
    """Forget the cached service login (tests, or after a role change)."""
    global _token
    with _lock:
        _token = None
