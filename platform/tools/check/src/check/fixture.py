"""A throwaway "outside" source for the checks.

The platform ships no source systems of its own: it connects to real ones
(`playgroundctl add-source`). So the checks make one for the duration of a
check: a database `check_outside` in the sandbox Postgres with a small table
and a dedicated read-only login, registered through the same `add-source` as
a real database (probe, OpenBao, network policy, registry), and removed
afterwards. No data outside the cluster is touched.

    with fixture.outside_source() as src:      # src.name, src.password, src.added (add-source's output)
        ...
"""

from __future__ import annotations

import json
import secrets
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass, field

from . import kube, web

NAME = "check-outside"
DB, ROLE, TABLE, ROWS = "check_outside", "check_outside_reader", "things", 50
HOST = "sandbox-rw.vetinari.svc"


@dataclass
class Source:
    name: str
    password: str = field(repr=False)
    added: subprocess.CompletedProcess


def registered() -> dict:
    """What `playgroundctl add-source` has registered (ConfigMap vetinari/outside-sources; no secrets)."""
    p = kube.kubectl("-n", "vetinari", "get", "configmap", "outside-sources", "-o", "jsonpath={.data.registry}", check=False)
    reg = json.loads(p.stdout) if p.returncode == 0 and p.stdout.strip() else {}
    return reg.get("sources", {})


def ctl(*args: str, stdin: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(["uv", "run", "--quiet", "--project", str(web.ROOT / "platform/tools/playgroundctl"),
                           "playgroundctl", *args], input=stdin, capture_output=True, text=True, env=kube.ENV,
                          timeout=600)


def _primary() -> str:
    return kube.kubectl("-n", "vetinari", "get", "pods", "-l", "cnpg.io/cluster=sandbox,cnpg.io/instanceRole=primary",
                        "-o", "jsonpath={.items[0].metadata.name}").stdout.strip()


def psql(sql: str, db: str = "postgres", check: bool = True) -> subprocess.CompletedProcess:
    """Run sql as the sandbox superuser, one statement at a time (stdin, so no transaction block)."""
    return kube.kubectl("-n", "vetinari", "exec", "-i", _primary(), "-c", "postgres", "--", "psql", "-U", "postgres",
                        "-d", db, "-qAtX", "-v", "ON_ERROR_STOP=1", input=sql, check=check)


def create() -> str:
    """The database, its table and the read-only login. Returns the login's password."""
    drop()
    pw = secrets.token_urlsafe(18)
    psql(f"CREATE ROLE {ROLE} LOGIN PASSWORD '{pw}';\nCREATE DATABASE {DB};\n")
    psql(f"""REVOKE ALL ON DATABASE {DB} FROM PUBLIC;
GRANT CONNECT ON DATABASE {DB} TO {ROLE};
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE TABLE public.{TABLE} AS SELECT i AS id, 'thing ' || i AS name FROM generate_series(1, {ROWS}) i;
GRANT USAGE ON SCHEMA public TO {ROLE};
GRANT SELECT ON public.{TABLE} TO {ROLE};
""", db=DB)
    return pw


def drop() -> None:
    psql(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE);\nDROP ROLE IF EXISTS {ROLE};\n", check=False)


def register(password: str, name: str = NAME) -> subprocess.CompletedProcess:
    return ctl("add-source", name, "--host", HOST, "--database", DB, "--user", ROLE, "--sslmode", "require",
               "--description", "check fixture: a throwaway outside database", "--secret-stdin", stdin=password + "\n")


def remove(name: str = NAME) -> None:
    ctl("remove-source", name)
    drop()


@contextmanager
def outside_source(name: str = NAME, keep: bool = False):
    """Create and register the fixture; remove both afterwards (unless keep)."""
    pw = create()
    try:
        yield Source(name, pw, register(pw, name))
    finally:
        if not keep:
            remove(name)
