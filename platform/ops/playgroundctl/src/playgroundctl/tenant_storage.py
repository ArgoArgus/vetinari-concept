"""playgroundctl sync-tenants: every current tenant has its schema, its folder of files and the S3 login that
reads them; a tenant that isn't current any more loses its login (its files and schema stay).

    playgroundctl sync-tenants     (a setup step of vetinari-widgets, and its CronJob every few minutes)

A tenant's files are the folder tenants/tenant_<id>/ in the `tenants` bucket (docs/tenant-storage-plan.md):
- staff (every person's S3 login) read, write and list the whole bucket, to upload them;
- the tenant's own login, tenant_<id>, reads and lists only its folder (Read and List on
  tenants/tenant_<id>/*: SeaweedFS refuses it the bucket's root and every other folder), with its keys in
  OpenBao at kv/playground/tenants/tenant_<id>/s3. Tenant renders read with it, so storage, not widget code,
  keeps tenants apart, as Postgres does for their schemas.

Current: entitlements.tenants with active, and today between starts and ends (as tokens). The schema comes
from entitlements.ensure_tenant (also what pipelines call); it's made here too so every tenant has one from
the start. Nothing here deletes files or schemas: how long a departed tenant's are kept is for retention.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

from . import backends as b

BUCKET = "tenants"
KV_ROOT = "playground/tenants"
PREFIX = "tenant_"          # entitlements.tenant_name(): logins, folders and schemas all carry it
CURRENT_SQL = """SELECT tenant_id, entitlements.tenant_name(tenant_id),
       EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = entitlements.tenant_name(tenant_id))
FROM entitlements.tenants
WHERE active AND (starts IS NULL OR starts <= current_date) AND (ends IS NULL OR ends >= current_date)
ORDER BY 1"""


def say(msg: str) -> None:
    print(msg, flush=True)


def grants(name: str) -> dict[str, tuple[str, ...]]:
    """The tenant login's actions: its own folder only (the /* matters: without it SeaweedFS denies all)."""
    return {f"{BUCKET}/{name}/*": ("Read", "List")}


def kv_path(name: str) -> str:
    return f"{KV_ROOT}/{name}/s3"


@dataclass(frozen=True)
class Plan:
    schemas: list[str]         # tenant ids without a schema yet
    folders: list[str]         # folder names to make
    logins: list[str]          # tenant logins to make or correct
    remove: list[str]          # tenant logins of tenants that aren't current


def plan(current: list[tuple[str, str, bool]], identities: dict[str, dict], folders: set[str]) -> Plan:
    """What to do, from the current tenants ((id, name, has schema)), the S3 logins and the bucket's folders.
    A login is corrected when its actions differ; the keys are checked when it is written (ensure_s3_identity)."""
    names = {n for _, n, _ in current}
    def wrong(n: str) -> bool:
        have = identities.get(n)
        want = [f"{a}:{p}" for p, acts in grants(n).items() for a in acts]
        return have is None or set(have.get("actions") or []) != set(want)
    return Plan(schemas=[t for t, _, has in current if not has],
                folders=sorted(names - folders),
                logins=sorted(n for n in names if wrong(n)),
                remove=sorted(n for n in identities if n.startswith(PREFIX) and n not in names))


def current_tenants() -> list[tuple[str, str, bool]]:
    rows = [r.split("|") for r in b.psql(CURRENT_SQL).splitlines() if r]
    return [(t, n, has == "t") for t, n, has in rows]


def bucket_folders() -> set[str]:
    out = b.weed(f"fs.ls /buckets/{BUCKET}")
    return {line.strip().rstrip("/") for line in out.splitlines()
            if line.strip().rstrip("/").startswith(PREFIX)}


def tenant_keys(name: str) -> dict:
    keys = b.kv_get(kv_path(name))
    if not keys:
        keys = {"access_key_id": b.random_key(20, "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"),
                "secret_access_key": b.random_key(40)}
        b.kv_put(kv_path(name), keys)
    return keys


def cmd_sync_tenants(_: argparse.Namespace) -> None:
    made = b.ensure_bucket(BUCKET)
    current = current_tenants()
    p = plan(current, b.s3_identities(), set() if made else bucket_folders())
    for tenant in p.schemas:
        say(f"tenant {tenant}: schema {b.psql(f'SELECT entitlements.ensure_tenant({b.sql_literal(tenant)})')}")
    if p.folders:
        b.weed(*(f"fs.mkdir /buckets/{BUCKET}/{n}" for n in p.folders))
        for n in p.folders:
            say(f"tenant folder {BUCKET}/{n}/: made")
    for n in p.logins:
        keys = tenant_keys(n)
        r = b.ensure_s3_identity(b.S3Identity(n, keys["access_key_id"], keys["secret_access_key"], grants(n)))
        say(f"tenant login {n}: {r} (reads {BUCKET}/{n}/ only; keys in kv/{kv_path(n)})")
    for n in p.remove:
        b.delete_s3_identity(n)
        if b.kv_get(kv_path(n)) is not None:
            b.kv_delete(kv_path(n))
        say(f"tenant login {n}: deleted (not a current tenant; its files and schema stay)")
    say(f"tenants: {len(current)} current, bucket {BUCKET} {'made' if made else 'there'}"
        + ("" if any((p.schemas, p.folders, p.logins, p.remove)) else ", nothing to change"))


def add_parsers(sub) -> None:
    sub.add_parser("sync-tenants", help="every current tenant's schema, folder of files and S3 login") \
        .set_defaults(fn=cmd_sync_tenants)
