"""A scripted browser: Keycloak sign-in for JupyterHub and the oauth2-proxy
protected UIs, from the host, without relying on host DNS for *.localhost."""

from __future__ import annotations

import atexit
import html
import os
import re
import socket
import subprocess
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[4]
CA = ROOT / ".certs" / "ca" / "rootCA.pem"
# The target's domain (set by the Taskfile: playground.localhost locally).
DOMAIN = os.environ.get("PLAYGROUND_DOMAIN", "playground.localhost")
NAMESPACE = os.environ.get("PLAYGROUND_NAMESPACE", "vetinari")
LOCAL = DOMAIN.endswith(".localhost")

_getaddrinfo = socket.getaddrinfo


def _resolve_playground(host, *args, **kwargs):
    # glibc (WSL, some Linux setups) doesn't resolve *.localhost subdomains;
    # browsers do. Send them to the cluster's ingress on 127.0.0.1, like a
    # browser would. Other domains resolve through DNS.
    if LOCAL and isinstance(host, str) and (host == DOMAIN or host.endswith("." + DOMAIN)):
        host = "127.0.0.1"
    return _getaddrinfo(host, *args, **kwargs)


socket.getaddrinfo = _resolve_playground


def ingress_addr(host: str) -> str:
    """Where a connection to host (a full *.DOMAIN name) goes: what a browser here would use."""
    return "127.0.0.1" if LOCAL else socket.gethostbyname(host)


def curl_resolve(host: str) -> list[str]:
    """curl arguments pinning host (a full *.DOMAIN name) to the ingress, for *.localhost."""
    return ["--resolve", f"{host}:443:127.0.0.1"] if LOCAL else []


_forward: dict = {}


def sandbox_dsn(user: str) -> str:
    """A libpq connection string for the sandbox from this machine, through
    `kubectl port-forward` (started on first use, stopped at exit). kubectl
    exits after one failed stream (a refused login, a reset), so a forward that
    has gone is started again. TLS is CNPG's own certificate, so sslmode=require."""
    if "proc" not in _forward or _forward["proc"].poll() is not None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        proc = subprocess.Popen(["kubectl", "-n", NAMESPACE, "port-forward", "svc/sandbox-rw", f"{port}:5432"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        atexit.register(proc.terminate)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), 1).close()
                break
            except OSError:
                time.sleep(0.2)
        _forward["port"], _forward["proc"] = port, proc
    return f"host=127.0.0.1 port={_forward['port']} dbname=sandbox user={user} sslmode=require"


def url(host: str, path: str = "/") -> str:
    return f"https://{host}.{DOMAIN}{path}"


class LoginFailed(RuntimeError):
    pass


def session() -> requests.Session:
    s = requests.Session()
    s.verify = str(CA)
    return s


def keycloak_login(s: requests.Session, resp: requests.Response, username: str, password: str) -> requests.Response:
    """Given a response showing Keycloak's login page, submit the form and
    follow the redirects back to the application."""
    m = re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', resp.text)
    if not m:
        raise LoginFailed(f"no Keycloak login form at {resp.url} (HTTP {resp.status_code})")
    action = html.unescape(m.group(1))
    r = s.post(action, data={"username": username, "password": password, "credentialId": ""},
               allow_redirects=True, timeout=60)
    if "kc-form-login" in r.text:
        raise LoginFailed(f"Keycloak rejected the login for {username}")
    return r


def open_protected(s: requests.Session, host: str, username: str, password: str, path: str = "/") -> requests.Response:
    """Open an oauth2-proxy protected URL, signing in through Keycloak if asked."""
    r = s.get(url(host, path), allow_redirects=True, timeout=60)
    if r.url.startswith(url("auth", "/realms/")):
        r = keycloak_login(s, r, username, password)
    return r


def hub_login(s: requests.Session, username: str, password: str) -> requests.Response:
    r = s.get(url("hub", "/hub/oauth_login"), allow_redirects=True, timeout=60)
    if r.url.startswith(url("auth", "/realms/")):
        r = keycloak_login(s, r, username, password)
    return r
