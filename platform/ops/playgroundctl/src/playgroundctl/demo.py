"""The demo set (docs/demo-plan.md): fake data that never mixes with real data.

    playgroundctl demo-setup          make or repair the demo's places, and register them (idempotent)
    playgroundctl demo-remove [--yes] remove all of it again (the chart vetinari-demo goes separately)

Its places, each the demo's alone:
- the database `demo` on its own Postgres server (CNPG cluster demo-db, PostGIS; the chart
  vetinari-demo makes the server), read through the login demo_reader and registered as the source
  `demo`, like any outside database;
- the SeaweedFS bucket `demo`, written by the identity demo-writer (the seed job's keys, in the
  Secret demo-writer) and read by demo-reader, registered as the store `demo`;
- the sandbox schema `demo`, owned by pipelines and readable like curated: the demo pipeline's output.

Its logins and keys are made once and kept in OpenBao (kv/playground/demo/credentials), so running
demo-setup again changes nothing that works. All of it is DEMO-ONLY.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import time

from . import backends as b
from . import outside

NAME = "demo"                       # the source, the store, the bucket and the sandbox schema
DB_CLUSTER = "demo-db"
DB = "demo"
DB_OWNER = "demo_owner"             # CNPG's initdb owner: the seed job writes as it (Secret demo-db-app)
DB_READER = "demo_reader"
WRITER, READER = "demo-writer", "demo-reader"   # SeaweedFS identities
WRITER_SECRET = "demo-writer"       # the writer's keys, for the seed job
KV = "playground/demo/credentials"
S3_ENDPOINT = "http://seaweedfs-s3.vetinari.svc:8333"
DESCRIPTION = "DEMO: fake data (Centurion, South Africa); see docs/demo-plan.md"


def say(msg: str) -> None:
    print(msg, flush=True)


# --- credentials: made once, kept in OpenBao ----------------------------------------------------

def credentials() -> dict:
    creds = b.kv_get(KV) or {}
    changed = False
    if not creds.get("reader_password"):
        creds["reader_password"] = b.random_key(32)
        changed = True
    for ident in (WRITER, READER):
        if not (creds.get(ident) or {}).get("access_key"):
            creds[ident] = {"access_key": "DEMO" + b.random_key(16).upper(), "secret_key": b.random_key(40)}
            changed = True
    if changed:
        b.kv_put(KV, creds)
    return creds


# --- the demo database ----------------------------------------------------------------------

def wait_for_db(timeout: int = 900) -> str:
    """The demo-db primary, once it is Ready (the first start pulls the PostGIS image)."""
    deadline = time.time() + timeout
    while True:
        try:
            pod = b.sandbox_pod(DB_CLUSTER)
            if b.run(["kubectl", "-n", "vetinari", "wait", "--for=condition=Ready", f"pod/{pod}",
                      "--timeout=10s"], check=False).returncode == 0:
                return pod
        except b.CommandError:
            pass
        if time.time() > deadline:
            raise b.CommandError(f"{DB_CLUSTER} isn't ready after {timeout} s (is the chart vetinari-demo installed?)")
        time.sleep(10)


def db_sql(reader_password: str) -> str:
    """PostGIS, and the read-only login: CONNECT and SELECT, nothing else (add-source checks)."""
    pw = b.sql_literal(reader_password)
    return f"""
CREATE EXTENSION IF NOT EXISTS postgis;
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{DB_READER}') THEN
    CREATE ROLE {DB_READER} LOGIN;
  END IF;
END $$;
ALTER ROLE {DB_READER} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE CONNECTION LIMIT 20 PASSWORD {pw};
ALTER ROLE {DB_READER} SET default_transaction_read_only = on;
REVOKE ALL ON DATABASE {DB} FROM PUBLIC;
GRANT CONNECT ON DATABASE {DB} TO {DB_OWNER}, {DB_READER};
GRANT USAGE ON SCHEMA public TO {DB_READER};
GRANT SELECT ON ALL TABLES IN SCHEMA public TO {DB_READER};
ALTER DEFAULT PRIVILEGES FOR ROLE {DB_OWNER} IN SCHEMA public GRANT SELECT ON TABLES TO {DB_READER};
"""


SANDBOX_SQL = f"""
CREATE SCHEMA IF NOT EXISTS {NAME} AUTHORIZATION pipelines;
COMMENT ON SCHEMA {NAME} IS '{DESCRIPTION}';
GRANT USAGE ON SCHEMA {NAME} TO PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE pipelines IN SCHEMA {NAME} GRANT SELECT ON TABLES TO PUBLIC;
"""


# --- the bucket ------------------------------------------------------------------------------

def identities(creds: dict) -> list[b.S3Identity]:
    return [b.S3Identity(WRITER, creds[WRITER]["access_key"], creds[WRITER]["secret_key"],
                         {NAME: ("Read", "Write", "List")}),
            b.S3Identity(READER, creds[READER]["access_key"], creds[READER]["secret_key"],
                         {NAME: ("Read", "List")})]


def writer_secret(creds: dict) -> dict:
    """The Secret the seed job writes the bucket with (keys on stdin to kubectl, never argv)."""
    return {"apiVersion": "v1", "kind": "Secret",
            "metadata": {"name": WRITER_SECRET, "namespace": "vetinari",
                         "labels": {"app.kubernetes.io/part-of": "vetinari", "vetinari/demo": "true"}},
            "type": "Opaque",
            "stringData": {"AWS_ACCESS_KEY_ID": creds[WRITER]["access_key"],
                           "AWS_SECRET_ACCESS_KEY": creds[WRITER]["secret_key"],
                           "S3_ENDPOINT": S3_ENDPOINT, "S3_BUCKET": NAME}}


# --- registering the source and the store ---------------------------------------------------

def _with_stdin(value: str, fn, a: argparse.Namespace) -> None:
    """Run an outside.cmd_* that reads its secret from stdin (--secret-stdin), handing it the value."""
    saved = sys.stdin
    sys.stdin = io.StringIO(value + "\n")
    try:
        fn(a)
    finally:
        sys.stdin = saved


def source_args() -> argparse.Namespace:
    return argparse.Namespace(name=NAME, kind="postgres", host=f"{DB_CLUSTER}-rw.vetinari.svc", port=5432,
                              database=DB, user=DB_READER, sslmode="require", description=DESCRIPTION,
                              secret_stdin=True, keep_on_failure=False)


def store_args(creds: dict) -> argparse.Namespace:
    return argparse.Namespace(name=NAME, bucket=NAME, endpoint=S3_ENDPOINT, region="us-east-1", prefix="",
                              url_style="path", access_key_id=creds[READER]["access_key"], anonymous=False,
                              description=DESCRIPTION, secret_stdin=True)


def source_registered(creds: dict) -> bool:
    have = b.kv_get(f"playground/sources/{NAME}") or {}
    want = source_args()
    return (have.get("host") == want.host and have.get("username") == DB_READER
            and have.get("password") == creds["reader_password"] and have.get("database") == DB)


def store_registered(creds: dict) -> bool:
    have = b.kv_get(f"playground/stores/{NAME}") or {}
    return (have.get("endpoint") == S3_ENDPOINT and have.get("bucket") == NAME
            and have.get("access_key_id") == creds[READER]["access_key"]
            and have.get("secret_access_key") == creds[READER]["secret_key"])


# --- commands --------------------------------------------------------------------------------

def cmd_demo_setup(_: argparse.Namespace) -> None:
    creds = credentials()
    say(f"demo: credentials in kv/{KV}")

    pod = wait_for_db()
    b.psql(db_sql(creds["reader_password"]), database=DB, cluster=DB_CLUSTER)
    postgis = b.psql("SELECT extversion FROM pg_extension WHERE extname = 'postgis'", database=DB, cluster=DB_CLUSTER)
    say(f"demo: database {DB} on {pod} (PostGIS {postgis}), read-only login {DB_READER}")

    b.psql(SANDBOX_SQL)
    say(f"demo: sandbox schema {NAME} (owned by pipelines, readable like curated)")

    made = b.ensure_bucket(NAME)
    for ident in identities(creds):
        say(f"demo: SeaweedFS identity {ident.name} ({', '.join(ident.actions())}): {b.ensure_s3_identity(ident)}")
    say(f"demo: bucket {NAME}: {'created' if made else 'there'}")
    b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(writer_secret(creds)))
    say(f"demo: Secret {WRITER_SECRET} (the seed job's keys for the bucket)")

    if source_registered(creds):
        say(f"demo: source {NAME} registered")
    else:
        _with_stdin(creds["reader_password"], outside.cmd_add_source, source_args())
    if store_registered(creds):
        say(f"demo: store {NAME} registered")
    else:
        _with_stdin(creds[READER]["secret_key"], outside.cmd_add_store, store_args(creds))
    say("demo: set up (its data comes from the seed job; docs/demo-plan.md)")


def cmd_demo_remove(a: argparse.Namespace) -> None:
    say("demo-remove deletes: the source and store `demo` (and their NetworkPolicy), the sandbox schema "
        f"`{NAME}` with its tables, the bucket `{NAME}` with its files, the identities {WRITER} and {READER}, "
        f"the Secret {WRITER_SECRET} and kv/{KV}. The database server demo-db goes with the chart vetinari-demo.")
    if not a.yes:
        if not sys.stdin.isatty():
            raise b.CommandError("not a terminal: confirm with --yes")
        if input("Remove them? [y/N] ").strip().lower() != "y":
            say("nothing removed")
            return
    for kind in ("source", "store"):
        outside.cmd_remove(argparse.Namespace(name=NAME), kind)
    b.psql(f"DROP SCHEMA IF EXISTS {NAME} CASCADE;")
    say(f"demo: sandbox schema {NAME} dropped")
    for name in (WRITER, READER):
        say(f"demo: identity {name}: {'deleted' if b.delete_s3_identity(name) else 'not there'}")
    say(f"demo: bucket {NAME}: {'deleted' if b.delete_bucket(NAME) else 'not there'}")
    b.run(["kubectl", "-n", "vetinari", "delete", "secret", WRITER_SECRET, "--ignore-not-found"])
    if b.kv_get(KV) is not None:
        b.kv_delete(KV)
    say(f"demo: kv/{KV} deleted; now remove the chart (helm uninstall vetinari-demo, or task demo:remove)")


def add_parsers(sub) -> None:
    sub.add_parser("demo-setup", help="make or repair the demo set's database login, bucket, sandbox schema, "
                   "source and store (idempotent)").set_defaults(fn=cmd_demo_setup)
    sp = sub.add_parser("demo-remove", help="remove what demo-setup made (asks first)")
    sp.add_argument("--yes", action="store_true", help="don't ask")
    sp.set_defaults(fn=cmd_demo_remove)
