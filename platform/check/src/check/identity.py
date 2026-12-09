"""Tokens and OpenBao reads as a demo user, from the host (task check style)."""

from __future__ import annotations

import requests

from . import web

REALM = web.url("auth", "/realms/playground/protocol/openid-connect/token")
BAO = web.url("bao", "/v1")


def keycloak_token(username: str, password: str) -> str:
    """Direct grant on the public demo-check client (aud: jupyterhub)."""
    r = requests.post(REALM, data={"grant_type": "password", "client_id": "demo-check",
                                   "username": username, "password": password, "scope": "openid"},
                      verify=str(web.CA), timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def bao_login(username: str, password: str) -> str:
    """Exchange the Keycloak token at auth/jwt-playground, like a notebook does."""
    r = requests.post(f"{BAO}/auth/jwt-playground/login",
                      json={"role": "notebook", "jwt": keycloak_token(username, password)},
                      verify=str(web.CA), timeout=30)
    r.raise_for_status()
    return r.json()["auth"]["client_token"]


def bao_read(token: str, path: str) -> requests.Response:
    return requests.get(f"{BAO}/{path}", headers={"X-Vault-Token": token}, verify=str(web.CA), timeout=30)
