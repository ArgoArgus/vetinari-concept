"""Tenants: who we show data to, and the tokens their pages prove it with.

    playgroundctl tenants [TENANT]            the synced tenants (M360 subscriptions, tenant files) and grants
    playgroundctl tenant-token TENANT --embed NAME [--days 30] [--note TEXT]
                                              a long-lived token for a page without a backend (a report)
    playgroundctl tenant-tokens               the issued tokens
    playgroundctl revoke-token JTI            stop one working (within 15 s)
    playgroundctl sync-tenancy                make the signing key; restore OpenBao from the mirror

Tenants and their grants come from the `entitlements` pipeline asset (sandbox
schema `entitlements`). Tokens are signed with the platform's key; a web app's
backend gets 10-minute tokens from the widget server (POST
/api/v1/tenant-token, with its embed's server secret, see add-embed --tenant),
and `tenant-token` issues long-lived ones that are recorded and revocable.

Kept in OpenBao KV playground/widgets/tenancy {signing_key, secrets (embed ->
sha256 of its server secret), tokens (jti -> ...)}, which the widget server
reads, and mirrored in the Secret vetinari/widget-tenancy, from which
sync-tenancy restores it (should OpenBao lose its data).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import secrets
import time

from . import backends as b

KV = "playground/widgets/tenancy"
MIRROR = ("vetinari", "widget-tenancy")


def say(msg: str) -> None:
    print(msg, flush=True)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def mirror() -> dict:
    p = b.run(["kubectl", "-n", MIRROR[0], "get", "secret", MIRROR[1], "-o", "jsonpath={.data.tenancy}"], check=False)
    if p.returncode != 0 or not p.stdout.strip():
        return {}
    return json.loads(base64.b64decode(p.stdout))


def save(doc: dict) -> None:
    b.kv_put(KV, doc)
    secret = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
              "metadata": {"name": MIRROR[1], "namespace": MIRROR[0],
                           "labels": {"app.kubernetes.io/managed-by": "playgroundctl"}},
              "data": {"tenancy": base64.b64encode(json.dumps(doc, sort_keys=True).encode()).decode()}}
    b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(secret))


def load() -> dict:
    """The tenancy settings, from OpenBao or else the mirror, with a signing key made if there is none."""
    doc = b.kv_get(KV) or mirror() or {}
    doc.setdefault("secrets", {})
    doc.setdefault("tokens", {})
    if not doc.get("signing_key"):
        doc["signing_key"] = base64.b64encode(secrets.token_bytes(32)).decode()
        save(doc)
        say("tenant token signing key: made")
    return doc


def set_secret(embed: str, secret: str | None) -> None:
    doc = load()
    if secret is None:
        doc["secrets"].pop(embed, None)
    else:
        doc["secrets"][embed] = hashlib.sha256(secret.encode()).hexdigest()
    save(doc)


def secret_matches(embed: str, secret: str) -> bool:
    want = load()["secrets"].get(embed)
    return bool(want) and hmac.compare_digest(want, hashlib.sha256(secret.encode()).hexdigest())


def _tenant_row(tenant: str) -> list[str]:
    out = b.psql(f"""SELECT tenant_id, name, provider, active::text, coalesce(starts::date::text, ''),
                            coalesce(ends::date::text, '') FROM entitlements.tenants
                     WHERE tenant_id = '{tenant.replace("'", "''")}'""")
    return out.split("|") if out else []


# --- commands ---------------------------------------------------------------------------------

def cmd_tenants(a: argparse.Namespace) -> None:
    if a.tenant:
        row = _tenant_row(a.tenant)
        if not row:
            raise b.CommandError(f"no tenant {a.tenant} (the `entitlements` asset writes them; has it run?)")
        say(f"{row[0]}: {row[1]} ({row[2]}), active {row[3]}, {row[4] or '…'} to {row[5] or '…'}")
        grants = b.psql(f"""SELECT dimension, count(*), string_agg(value, ', ' ORDER BY value)
                            FROM entitlements.grants WHERE tenant_id = '{a.tenant.replace("'", "''")}'
                            GROUP BY 1 ORDER BY 1""")
        for line in grants.splitlines():
            dim, n, values = line.split("|", 2)
            if dim == "location_type":
                values = b.psql(f"""SELECT string_agg(t.name, ', ' ORDER BY t.name) FROM entitlements.grants g
                                    JOIN entitlements.location_types t ON t.location_type_id = g.value
                                    WHERE g.tenant_id = '{a.tenant.replace("'", "''")}' AND g.dimension = 'location_type'""") \
                    or values
            say(f"  {dim:14} {n:>4}  {values[:160]}{'…' if len(values) > 160 else ''}")
        return
    rows = b.psql("""SELECT t.tenant_id, t.name, t.provider, t.active::text, t.demo::text,
                            coalesce(string_agg(g.value, ',' ORDER BY g.value) FILTER (WHERE g.dimension = 'country'), '')
                     FROM entitlements.tenants t LEFT JOIN entitlements.grants g USING (tenant_id)
                     GROUP BY 1, 2, 3, 4, 5 ORDER BY 3 DESC, 2""")
    if not rows:
        say("no tenants yet: materialise the `entitlements` asset in Dagster (group entitlements)")
    for line in rows.splitlines():
        tid, name, provider, active, demo, countries = line.split("|")
        flags = ("" if active == "true" else "  inactive") + ("  demo" if demo == "true" else "")
        say(f"{tid:46} {name[:40]:40} {countries or '-':10}{flags}")


def cmd_tenant_token(a: argparse.Namespace) -> None:
    from . import widgets

    row = _tenant_row(a.tenant)
    if not row:
        raise b.CommandError(f"no tenant {a.tenant} (playgroundctl tenants lists them)")
    if row[3] != "true":
        raise b.CommandError(f"tenant {a.tenant} isn't active")
    embed = widgets.mirror().get(a.embed)
    if not embed or not embed.get("tenant"):
        raise b.CommandError(f"no tenant embed {a.embed} (playgroundctl add-embed {a.embed} --tenant ...)")
    tenants = embed.get("tenants") or ["*"]
    if "*" not in tenants and a.tenant not in tenants and not any(
            t.endswith(":*") and a.tenant.startswith(t[:-1]) for t in tenants):
        raise b.CommandError(f"embed {a.embed} doesn't serve tenant {a.tenant}")
    doc = load()
    now = int(time.time())
    claims = {"v": 1, "t": a.tenant, "a": a.embed, "iat": now, "exp": now + a.days * 86400,
              "jti": secrets.token_hex(8), "iss": "issued"}
    payload = _b64(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode())
    token = payload + "." + _b64(hmac.new(base64.b64decode(doc["signing_key"]), payload.encode(),
                                          hashlib.sha256).digest())
    doc["tokens"][claims["jti"]] = {"tenant": a.tenant, "embed": a.embed, "exp": claims["exp"], "note": a.note,
                                    "created": time.strftime("%Y-%m-%d %H:%M")}
    save(doc)
    if a.quiet:
        print(token)
        return
    say(f"token {claims['jti']} for {a.tenant} on embed {a.embed}, valid {a.days} days "
        f"(revoke: playgroundctl revoke-token {claims['jti']})")
    say(f"  in the page: <script type=\"module\" src=\".../embed.js?key={embed['key']}\" data-token=\"{token}\"></script>")


def cmd_tenant_tokens(_: argparse.Namespace) -> None:
    tokens = load()["tokens"]
    if not tokens:
        say("no issued tenant tokens")
    now = time.time()
    for jti, t in sorted(tokens.items(), key=lambda kv: kv[1].get("created", "")):
        state = "expired" if t["exp"] < now else f"until {time.strftime('%Y-%m-%d', time.localtime(t['exp']))}"
        say(f"{jti}  {t['tenant']:40} embed {t['embed']:20} {state}  {t.get('note') or ''}")


def cmd_revoke_token(a: argparse.Namespace) -> None:
    doc = load()
    if doc["tokens"].pop(a.jti, None) is None:
        raise b.CommandError(f"no issued token {a.jti} (playgroundctl tenant-tokens lists them)")
    save(doc)
    say(f"token {a.jti}: revoked (the widget server refuses it within 15 s)")


def cmd_sync_tenancy(_: argparse.Namespace) -> None:
    kv, mir = b.kv_get(KV), mirror()
    if mir and kv != mir:
        b.kv_put(KV, mir)
        say("tenancy settings: restored to OpenBao from the mirror")
    doc = load()
    now = time.time()
    expired = [j for j, t in doc["tokens"].items() if t["exp"] < now - 86400]
    for j in expired:
        doc["tokens"].pop(j)
    if expired:
        save(doc)
    say(f"tenancy: signing key present, {len(doc['secrets'])} embed secret(s), {len(doc['tokens'])} issued token(s)")


def add_parsers(sub) -> None:
    sp = sub.add_parser("tenants", help="the synced tenants and their grants")
    sp.add_argument("tenant", nargs="?")
    sp.set_defaults(fn=cmd_tenants)
    sp = sub.add_parser("tenant-token", help="issue a long-lived tenant token (a page without a backend)")
    sp.add_argument("tenant")
    sp.add_argument("--embed", required=True, help="the tenant embed whose pages use it")
    sp.add_argument("--days", type=int, default=30)
    sp.add_argument("--note", default="")
    sp.add_argument("--quiet", action="store_true", help="print only the token")
    sp.set_defaults(fn=cmd_tenant_token)
    sub.add_parser("tenant-tokens", help="list issued tenant tokens").set_defaults(fn=cmd_tenant_tokens)
    sp = sub.add_parser("revoke-token", help="revoke an issued tenant token")
    sp.add_argument("jti")
    sp.set_defaults(fn=cmd_revoke_token)
    sub.add_parser("sync-tenancy", help="make the signing key; restore tenancy settings to OpenBao") \
        .set_defaults(fn=cmd_sync_tenancy)
