"""Thin wrappers that run each system's own admin CLI inside its pod.

Everything goes through `kubectl exec`, so the CLI needs only the demo
kubeconfig: no host DNS for *.playground.localhost, no admin passwords on the
workstation. Secrets are passed on stdin, never in argv, and never printed.
"""

from __future__ import annotations

import base64
import json
import secrets
import string
import os
import subprocess
from dataclasses import dataclass


class CommandError(RuntimeError):
    pass


# The playground's web domain (every UI is https://<name>.<domain>) and its
# namespace: set by Tilt and the Taskfile for the target (local or dev).
DOMAIN = os.environ.get("PLAYGROUND_DOMAIN", "playground.localhost")


def run(args: list[str], stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(args, input=stdin, capture_output=True, text=True)
    if check and proc.returncode != 0:
        # stderr only: stdout may carry secrets (weed shell echoes identities).
        raise CommandError(f"{' '.join(args[:6])} ... failed: {proc.stderr.strip()[-800:]}")
    return proc


def random_key(n: int, alphabet: str = string.ascii_letters + string.digits) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(n))


# --- OpenBao -----------------------------------------------------------------

_root_token: list[str] = []


def root_token() -> str:
    """OpenBao's root token, kept by vetinari-secrets' openbao-init step in the Secret
    openbao-root (DEMO ONLY), or BAO_ROOT_TOKEN."""
    if not _root_token:
        tok = os.environ.get("BAO_ROOT_TOKEN") or base64.b64decode(run(
            ["kubectl", "-n", "vetinari", "get", "secret", "openbao-root", "-o", "jsonpath={.data.token}"]).stdout).decode()
        _root_token.append(tok)
    return _root_token[0]


def bao(*args: str, stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    """The bao CLI inside the OpenBao pod, as root."""
    return run(["kubectl", "-n", "vetinari", "exec", "-i", "openbao-0", "--",
                "env", "BAO_ADDR=http://127.0.0.1:8200", f"BAO_TOKEN={root_token()}", "bao", *args],
               stdin=stdin, check=check)


def kv_get(path: str) -> dict | None:
    proc = bao("kv", "get", "-mount=kv", "-format=json", path, check=False)
    if proc.returncode != 0:
        if "No value found" in proc.stderr or proc.returncode == 2:
            return None
        raise CommandError(proc.stderr.strip())
    return json.loads(proc.stdout)["data"]["data"]


def kv_put(path: str, data: dict) -> None:
    bao("kv", "put", "-mount=kv", path, "-", stdin=json.dumps(data))


def kv_delete(path: str) -> None:
    bao("kv", "metadata", "delete", "-mount=kv", path)


def bao_read(path: str) -> dict | None:
    proc = bao("read", "-format=json", path, check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    return json.loads(proc.stdout).get("data")


def bao_write(path: str, data: dict) -> None:
    bao("write", path, "-", stdin=json.dumps(data))


def bao_delete(path: str) -> None:
    bao("delete", path)


def auth_accessor(mount: str) -> str | None:
    mounts = json.loads(bao("auth", "list", "-format=json").stdout)
    return (mounts.get(f"{mount}/") or {}).get("accessor")


# --- Sandbox Postgres (superuser over the pod's local socket) ----------------

def sandbox_pod(cluster: str = "sandbox") -> str:
    """The primary pod of a CNPG cluster in the namespace (the sandbox unless named)."""
    out = run(["kubectl", "-n", "vetinari", "get", "pods", "-l",
               f"cnpg.io/cluster={cluster},cnpg.io/instanceRole=primary",
               "-o", "jsonpath={.items[0].metadata.name}"], check=False).stdout.strip()
    if not out:
        raise CommandError(f"{cluster} primary pod not found")
    return out


def psql(sql: str, database: str = "sandbox", cluster: str = "sandbox") -> str:
    """SQL as the postgres superuser over the primary's local socket (no password stored)."""
    return run(["kubectl", "-n", "vetinari", "exec", "-i", sandbox_pod(cluster), "-c", "postgres", "--",
                "psql", "-U", "postgres", "-d", database, "-qAtX", "-v", "ON_ERROR_STOP=1"],
               stdin=sql).stdout.strip()


def sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


# --- Keycloak (kcadm in the pod, logged in with its own admin password) -------

_KC_LOGIN = (
    'export HOME=/tmp; /opt/keycloak/bin/kcadm.sh config credentials --config /tmp/kcadm.config '
    '--server http://localhost:8080 --realm master --user admin '
    '--password "$KC_BOOTSTRAP_ADMIN_PASSWORD" >/dev/null 2>&1; '
    'exec /opt/keycloak/bin/kcadm.sh "$@" --config /tmp/kcadm.config'
)


def kcadm(*args: str, stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run(["kubectl", "-n", "vetinari", "exec", "-i", "deploy/keycloak", "--",
                "sh", "-c", _KC_LOGIN, "kcadm", *args], stdin=stdin, check=check)


def kc_json(*args: str):
    out = kcadm(*args).stdout.strip()
    return json.loads(out) if out else None


# --- SeaweedFS (weed shell in the pod) ---------------------------------------

def weed(*commands: str) -> str:
    return run(["kubectl", "-n", "vetinari", "exec", "-i", "deploy/seaweedfs", "--", "weed", "shell"],
               stdin="\n".join(commands) + "\n").stdout


def s3_identities() -> dict[str, dict]:
    """Current identities, from `s3.configure` with no arguments (a JSON dump)."""
    out = weed("s3.configure")
    start, end = out.find("{"), out.rfind("}")
    if start < 0:
        return {}
    conf = json.loads(out[start:end + 1])
    return {i["name"]: i for i in conf.get("identities") or []}


@dataclass(frozen=True)
class S3Identity:
    name: str
    access_key: str
    secret_key: str
    # bucket -> actions, for example {"curated": ("Read", "List")}
    grants: dict[str, tuple[str, ...]]

    def actions(self) -> list[str]:
        if "*" in self.grants:
            return list(self.grants["*"])
        return [f"{a}:{b}" for b, acts in self.grants.items() for a in acts]


def ensure_s3_identity(ident: S3Identity) -> str:
    """Make the identity exactly match: s3.configure only ever adds actions and
    keys, so a mismatch is fixed by deleting and recreating the identity."""
    current = s3_identities().get(ident.name)
    if current is not None:
        keys = {(c["accessKey"], c["secretKey"]) for c in current.get("credentials") or []}
        if keys == {(ident.access_key, ident.secret_key)} and set(current.get("actions") or []) == set(ident.actions()):
            return "unchanged"
        weed(f"s3.configure -user {ident.name} -delete -apply")
    weed(f"s3.configure -user {ident.name} -access_key {ident.access_key} "
         f"-secret_key {ident.secret_key} -actions {','.join(ident.actions())} -apply")
    return "updated" if current is not None else "created"


def delete_s3_identity(name: str) -> bool:
    if name not in s3_identities():
        return False
    weed(f"s3.configure -user {name} -delete -apply")
    return True


def buckets() -> set[str]:
    out = weed("s3.bucket.list")
    names = set()
    for line in out.splitlines():
        line = line.strip().lstrip(">").strip()
        if line and not line.startswith(("master", "Shell")):
            names.add(line.split()[0].rstrip(":"))
    return names


def ensure_bucket(name: str) -> bool:
    if name in buckets():
        return False
    weed(f"s3.bucket.create -name {name}")
    return True


def delete_bucket(name: str) -> bool:
    if name not in buckets():
        return False
    weed(f"s3.bucket.delete -name {name}")
    return True


# --- Gitea (the projects repository) ---------------------------------------------

GITEA = ["kubectl", "-n", "vetinari", "exec", "-i", "deploy/gitea", "--"]
GITEA_ADMIN = "playground-admin"

# The admin password (first stdin line) and the request body (the rest) both
# arrive on stdin; curl runs inside the Gitea pod against localhost.
_GITEA_CURL = r'''IFS= read -r P
body=$(cat)
if [ -n "$body" ]; then
  printf '%s' "$body" | curl -sS -u "$U:$P" -X "$1" -H 'Content-Type: application/json' \
    --data-binary @- -w '\n%{http_code}' "http://localhost:3000/api/v1$2"
else
  curl -sS -u "$U:$P" -X "$1" -w '\n%{http_code}' "http://localhost:3000/api/v1$2"
fi'''


def gitea_deployed() -> bool:
    proc = run(["kubectl", "-n", "vetinari", "get", "deploy", "gitea",
                "-o", "jsonpath={.status.readyReplicas}"], check=False)
    return proc.returncode == 0 and proc.stdout.strip() not in ("", "0")


def gitea_cli(*args: str, stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run([*GITEA, "gitea", *args], stdin=stdin, check=check)


def gitea_api(method: str, path: str, body: dict | None = None, password: str = "",
              ok: tuple[int, ...] = (200, 201, 204)) -> tuple[int, object]:
    """Gitea's API as the local admin. Returns (status, parsed JSON or None)."""
    stdin = password + "\n" + (json.dumps(body) if body is not None else "")
    proc = run([*GITEA, "env", f"U={GITEA_ADMIN}", "sh", "-c", _GITEA_CURL, "sh", method, path], stdin=stdin)
    text, _, code = proc.stdout.rpartition("\n")
    status = int(code or 0)
    if ok and status not in ok:
        raise CommandError(f"gitea {method} {path}: HTTP {status} {text[:300]}")
    try:
        return status, json.loads(text) if text.strip() else None
    except ValueError:
        return status, None


def gitea_token(user: str, name: str, scopes: str) -> str:
    """A new access token for `user` (Gitea shows a token only once)."""
    return gitea_cli("admin", "user", "generate-access-token", "--username", user,
                     "--token-name", name, "--scopes", scopes, "--raw").stdout.strip()


def gitea_token_works(token: str, user: str) -> bool:
    """Whether `token` still works for `user`. A token without the read:user
    scope (git-sync's read-only one) can't ask who it is, so it counts as
    working if it can read the projects repository."""
    def get(path: str) -> tuple[int, str]:
        proc = run([*GITEA, "sh", "-c", 'IFS= read -r T; curl -s -w "\n%{http_code}" -H "Authorization: token $T" '
                    f'http://localhost:3000/api/v1{path}'], stdin=token + "\n", check=False)
        body, _, code = proc.stdout.rpartition("\n")
        return int(code or 0), body
    code, body = get("/user")
    if code == 200:
        try:
            return json.loads(body).get("login") == user
        except ValueError:
            return False
    return code == 403 and get("/repos/playground/projects")[0] == 200
