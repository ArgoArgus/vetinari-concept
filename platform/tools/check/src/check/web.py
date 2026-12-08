"""A scripted browser: Keycloak sign-in for JupyterHub and the oauth2-proxy
protected UIs, from the host, without relying on host DNS for *.localhost."""

from __future__ import annotations

import html
import re
import socket
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[5]
CA = ROOT / ".certs" / "ca" / "rootCA.pem"
DOMAIN = "playground.localhost"

_getaddrinfo = socket.getaddrinfo


def _resolve_playground(host, *args, **kwargs):
    # glibc (WSL, some Linux setups) doesn't resolve *.localhost subdomains;
    # browsers do. Send them to Traefik on 127.0.0.1, like a browser would.
    if isinstance(host, str) and (host == DOMAIN or host.endswith("." + DOMAIN)):
        host = "127.0.0.1"
    return _getaddrinfo(host, *args, **kwargs)


socket.getaddrinfo = _resolve_playground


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
