"""Sources and stores outside the platform: real Postgres or MySQL databases
and S3-compatible buckets, each with a fixed read-only login.

    playgroundctl add-source <name> --host H --database D --user U [--kind postgres|mysql] [--port P]
                                     [--sslmode require]
    playgroundctl add-store  <name> --bucket B [--endpoint URL] [--region R] [--prefix P]
                                     [--access-key-id K | --anonymous] [--url-style vhost|path]
    playgroundctl sources                    what is registered, and whether OpenBao still has it
    playgroundctl remove-source|remove-store <name>
    playgroundctl sync-outside               re-resolve addresses; rewrite policies and the proxy allow-list

Passwords and secret keys are read from a prompt (or stdin with
--secret-stdin), never from the command line, and go only to OpenBao (KV
playground/sources/<name>, playground/stores/<name>), which people,
pipelines, apps and the widget server can read.

Each source is tried from inside the cluster before it is saved: name
resolution, the network path, the login, and that the login is read-only.
Databases get a NetworkPolicy for their addresses; buckets are reached
through the egress proxy, whose allow-list gets their hosts.

What the platform remembers about them (no secrets) is in ConfigMap
vetinari/outside-sources, so policies and the allow-list survive an OpenBao
restart; the logins live only in OpenBao, and `sources --check` says which to re-add if it lost them.
"""

from __future__ import annotations

import argparse
import getpass
import json
import re
import sys
import time
from urllib.parse import urlsplit

from . import backends as b

NAME = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
DEFAULT_PORT = {"postgres": 5432, "mysql": 3306}
LABEL = {"postgres": "PostgreSQL", "mysql": "MySQL"}
MIRROR = ("vetinari", "outside-sources")                 # ConfigMap: what is registered (no secrets)
ALLOWLIST = ("vetinari", "egress-proxy-allowed")  # ConfigMap: the proxy's allowed hosts
PROXY = "http://egress-proxy.vetinari.svc:3128"
# Always allowed through the proxy: the platform's own SeaweedFS (DuckDB sends
# every S3 request through the proxy once one is set).
ALWAYS_ALLOWED = ["seaweedfs-s3.vetinari.svc", "seaweedfs-s3.vetinari.svc.cluster.local"]
# Pods that may reach outside databases: notebook servers, Dagster runs,
# CloudBeaver, the widget server and the probe below. (Apps read curated data only.)
CONSUMERS = ["singleuser-server", "run_worker", "sql-editor", "widget-server", "app-server", "source-probe"]
PROBE_LABELS = {"app.kubernetes.io/component": "source-probe"}


def say(msg: str) -> None:
    print(msg, flush=True)


# --- the mirror ConfigMap ------------------------------------------------------------

def mirror() -> dict:
    p = b.run(["kubectl", "-n", MIRROR[0], "get", "configmap", MIRROR[1], "-o", "jsonpath={.data.registry}"],
              check=False)
    if p.returncode != 0 or not p.stdout.strip():
        return {"sources": {}, "stores": {}}
    return json.loads(p.stdout)


def save_mirror(reg: dict) -> None:
    cm = {"apiVersion": "v1", "kind": "ConfigMap",
          "metadata": {"name": MIRROR[1], "namespace": MIRROR[0],
                       "labels": {"app.kubernetes.io/managed-by": "playgroundctl"}},
          "data": {"registry": json.dumps(reg, indent=2, sort_keys=True)}}
    b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(cm))


# --- network: per-source NetworkPolicy, and the proxy allow-list ---------------------

def source_policy(name: str, ips: list[str], port: int) -> dict:
    return {
        "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
        "metadata": {"name": f"outside-source-{name}", "namespace": "vetinari",
                     "labels": {"app.kubernetes.io/managed-by": "playgroundctl"}},
        "spec": {
            "podSelector": {"matchExpressions": [
                {"key": "app.kubernetes.io/component", "operator": "In", "values": CONSUMERS}]},
            "policyTypes": ["Egress"],
            "egress": [{"to": [{"ipBlock": {"cidr": f"{ip}/32"}} for ip in ips],
                        "ports": [{"port": port, "protocol": "TCP"}]}],
        },
    }


def apply_source_policy(name: str, ips: list[str], port: int) -> None:
    b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(source_policy(name, ips, port)))


def store_hosts(entry: dict) -> list[str]:
    """The host names the proxy must allow for a store."""
    host = entry["endpoint"].split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]
    hosts = [host]
    if entry.get("url_style", "vhost") == "vhost":
        hosts.append(f"{entry['bucket']}.{host}")
    return hosts


def tile_hosts(servers: dict) -> set[str]:
    """The registered tile servers' host names. Browsers fetch tiles themselves; through the proxy, notebooks can
    too (widget pictures, reading tiles in Python)."""
    return {urlsplit(s["url"]).hostname for s in servers.values() if urlsplit(s.get("url", "")).hostname}


def apply_allowlist(reg: dict, tile_servers: dict | None = None) -> bool:
    """Write the proxy's allow-list (the stores' and the tile servers' hosts); restart the proxy if it changed."""
    if tile_servers is None:
        from .tiles import mirror as tiles_mirror
        tile_servers = tiles_mirror()
    hosts = sorted(set(ALWAYS_ALLOWED) | {h for s in reg["stores"].values() for h in s["hosts"]}
                   | tile_hosts(tile_servers))
    wanted = "\n".join(hosts) + "\n"
    p = b.run(["kubectl", "-n", ALLOWLIST[0], "get", "configmap", ALLOWLIST[1], "-o",
               "jsonpath={.data.domains}"], check=False)
    if p.returncode == 0 and p.stdout == wanted:
        return False
    cm = {"apiVersion": "v1", "kind": "ConfigMap",
          "metadata": {"name": ALLOWLIST[1], "namespace": ALLOWLIST[0],
                       "labels": {"app.kubernetes.io/managed-by": "playgroundctl"}},
          "data": {"domains": wanted}}
    b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(cm))
    exists = b.run(["kubectl", "-n", "vetinari", "get", "deploy", "egress-proxy"], check=False).returncode == 0
    if exists:
        b.run(["kubectl", "-n", "vetinari", "rollout", "restart", "deploy/egress-proxy"])
        b.run(["kubectl", "-n", "vetinari", "rollout", "status", "deploy/egress-proxy", "--timeout=180s"])
    return True


# --- probes, run from inside the cluster ---------------------------------------------

RESOLVE = r"""
import json, socket, sys
host = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.readline().strip()
try:
    ips = sorted({a[4][0] for a in socket.getaddrinfo(host, None, socket.AF_INET)})
    print(json.dumps({"ips": ips}))
except OSError as e:
    print(json.dumps({"error": str(e)}))
"""

PROBE_POSTGRES = r"""
import json, sys, time
cfg = json.loads(sys.stdin.readline())
out = {}
try:
    import psycopg
    t = time.time()
    with psycopg.connect(host=cfg["host"], port=cfg["port"], dbname=cfg["database"], user=cfg["username"],
                         password=cfg["password"], sslmode=cfg["sslmode"], connect_timeout=15,
                         **({"sslrootcert": "system"} if cfg["sslmode"] in ("verify-ca", "verify-full") else {})) as c:
        out["connect_ms"] = int((time.time() - t) * 1000)
        out["user"], out["version"] = c.execute("SELECT current_user, split_part(version(), ' ', 2)").fetchone()
        out["tls"] = c.pgconn.ssl_in_use
        out["can_create"] = c.execute("SELECT has_database_privilege(current_database(), 'CREATE')").fetchone()[0]
        out["writable_tables"] = c.execute(
            "SELECT count(*) FROM information_schema.table_privileges WHERE grantee = current_user "
            "AND privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE')").fetchone()[0]
        rows = c.execute(
            "SELECT table_schema, count(*) FROM information_schema.tables "
            "WHERE table_schema NOT IN ('pg_catalog', 'information_schema') "
            "AND has_table_privilege(quote_ident(table_schema) || '.' || quote_ident(table_name), 'SELECT') "
            "GROUP BY 1 ORDER BY 2 DESC LIMIT 8").fetchall()
        out["readable"] = {s: n for s, n in rows}
except Exception as e:
    out["error"] = f"{type(e).__name__}: {str(e).strip()[:400]}"
print(json.dumps(out))
"""

PROBE_MYSQL = r"""
import json, re, sys, time
cfg = json.loads(sys.stdin.readline())
out = {}
try:
    import pymysql
    mode = cfg["sslmode"]
    ssl = (None if mode == "disable" else
           {"ca": "/etc/ssl/certs/ca-certificates.crt", "check_hostname": mode == "verify-full"}
           if mode in ("verify-ca", "verify-full") else {"check_hostname": False})
    t = time.time()
    c = pymysql.connect(host=cfg["host"], port=int(cfg["port"]), user=cfg["username"], password=cfg["password"],
                        database=cfg["database"], connect_timeout=15, ssl=ssl)
    try:
        out["connect_ms"] = int((time.time() - t) * 1000)
        with c.cursor() as cur:
            cur.execute("SELECT current_user(), version()")
            out["user"], out["version"] = cur.fetchone()
            cur.execute("SHOW SESSION STATUS LIKE 'Ssl_cipher'")
            row = cur.fetchone()
            out["tls"] = bool(row and row[1])
            cur.execute("SHOW GRANTS")
            grants = [g[0] for g in cur.fetchall()]
            write = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|ALL PRIVILEGES)\b")
            out["can_create"] = any(re.search(r"\b(CREATE|ALL PRIVILEGES)\b", g) for g in grants)
            out["writable_tables"] = sum(1 for g in grants if write.search(g))
            cur.execute("SELECT table_schema, count(*) FROM information_schema.tables "
                        "WHERE table_schema NOT IN ('mysql', 'information_schema', 'performance_schema', 'sys') "
                        "GROUP BY 1 ORDER BY 2 DESC LIMIT 8")
            out["readable"] = {s: n for s, n in cur.fetchall()}
    finally:
        c.close()
except Exception as e:
    out["error"] = f"{type(e).__name__}: {str(e).strip()[:400]}"
print(json.dumps(out))
"""

PROBE_S3 = r"""
import json, sys
cfg = json.loads(sys.stdin.readline())
out = {}
try:
    import s3fs
    kw = {"anon": True} if cfg.get("anonymous") else {"key": cfg["access_key_id"], "secret": cfg["secret_access_key"]}
    fs = s3fs.S3FileSystem(**kw, client_kwargs={"endpoint_url": cfg["endpoint"], "region_name": cfg["region"]},
                           config_kwargs={"proxies": {"http": cfg["proxy"], "https": cfg["proxy"]},
                                          "s3": {"addressing_style": "virtual" if cfg["url_style"] == "vhost" else "path"},
                                          "connect_timeout": 15, "retries": {"max_attempts": 2}})
    root = "/".join(p for p in (cfg["bucket"], cfg.get("prefix", "").strip("/")) if p)
    entries = fs.ls(root, detail=True)
    out["entries"] = len(entries)
    out["sample"] = [e["name"].split("/", 1)[-1] + ("/" if e["type"] == "directory" else "") for e in entries[:8]]
    exts = {}
    for e in entries:
        if e["type"] == "file" and "." in e["name"].rsplit("/", 1)[-1]:
            ext = e["name"].rsplit(".", 1)[-1].lower()
            exts[ext] = exts.get(ext, 0) + 1
    out["formats"] = exts
except Exception as e:
    out["error"] = f"{type(e).__name__}: {str(e).strip()[:400]}"
print(json.dumps(out))
"""


def notebook_image() -> str:
    for args in (["deploy", "marimo-apps", "-o", "jsonpath={.spec.template.spec.containers[?(@.name=='marimo')].image}"],
                 ["pods", "-l", "component=singleuser-server", "-o", "jsonpath={.items[0].spec.containers[0].image}"]):
        p = b.run(["kubectl", "-n", "vetinari", "get", *args], check=False)
        if p.returncode == 0 and p.stdout.strip():
            return p.stdout.strip()
    raise b.CommandError("no running pod with the notebook image: start a notebook server or the app server")


def probe(code: str, stdin: str = "", image: str | None = None, args: list[str] | None = None) -> dict:
    """Run `python -c code` in a throwaway pod in the namespace (labelled as a probe,
    so it gets the sources' network rules); secrets only on stdin."""
    image = image or notebook_image()
    name = f"source-probe-{int(time.time() * 1000) % 100000}"
    container = {"name": "probe", "image": image, "command": ["python", "-c", code, *(args or [])],
                 "stdin": True, "stdinOnce": True, "securityContext": {"runAsUser": 1000}}
    overrides = {"metadata": {"labels": PROBE_LABELS}, "spec": {"containers": [container]}}
    p = b.run(["kubectl", "-n", "vetinari", "run", name, "--rm", "-i", "--quiet", "--restart=Never",
               f"--image={image}", f"--overrides={json.dumps(overrides)}", "--pod-running-timeout=5m"],
              stdin=stdin + "\n", check=False)
    lines = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
    if not lines:
        raise b.CommandError(f"probe pod failed: {(p.stderr or p.stdout).strip()[-400:]}")
    return json.loads(lines[-1])


def resolve(host: str) -> list[str]:
    if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", host):
        return [host]
    res = probe(RESOLVE, image="python:3.13.16-slim-trixie", args=[host])
    if res.get("error") or not res.get("ips"):
        raise b.CommandError(f"{host} doesn't resolve from inside the cluster ({res.get('error', 'no addresses')}). "
                             "A host on a VPN or private DNS may need the VPN on in Docker/WSL too.")
    return res["ips"]


def explain(error: str) -> str:
    e = error.lower()
    if "timeout" in e or "timed out" in e:
        return ("no answer: a firewall or security group may not allow this workstation's public address, "
                "or a VPN route isn't reaching Docker/WSL")
    if "password authentication failed" in e or "invalid authorization" in e or "accessdenied" in e \
            or "access denied" in e \
            or "invalidaccesskeyid" in e or "signaturedoesnotmatch" in e:
        return "the login was refused: check the user/key and the password/secret"
    if "does not support ssl" in e:
        return ("the server doesn't offer TLS at all: --sslmode prefer connects unencrypted "
                "(acceptable for public data only; ask for TLS for anything else)")
    if "ssl" in e or "certificate" in e:
        return "TLS failed: try --sslmode require (encrypted, no certificate check) or check the server's certificate"
    if "does not exist" in e or "nosuchbucket" in e or "unknown database" in e:
        return "the database/bucket name is wrong"
    if "forbidden" in e or "403" in e:
        return ("the proxy or the store refused the request (a store without keys must allow anonymous "
                "listing; otherwise give --access-key-id)")
    return "see the error above"


# --- secrets in, KV out ----------------------------------------------------------------

def read_secret(prompt: str, from_stdin: bool) -> str:
    if from_stdin:
        value = sys.stdin.readline().rstrip("\n")
    else:
        value = getpass.getpass(prompt)
    if not value:
        raise b.CommandError("empty secret")
    return value


def validate(name: str, kind: str) -> str:
    if not NAME.match(name):
        raise SystemExit(f"invalid {kind} name {name!r}: lowercase letters, digits and dashes, 2-31 chars")
    return name


# --- commands ----------------------------------------------------------------------------

def cmd_add_source(a: argparse.Namespace) -> None:
    name = validate(a.name, "source")
    a.port = a.port or DEFAULT_PORT[a.kind]
    if a.kind == "mysql" and a.sslmode == "prefer":
        raise SystemExit("--sslmode prefer is for Postgres; for MySQL use disable, require, verify-ca or verify-full")
    password = read_secret(f"Password for {a.user}@{a.host}/{a.database}: ", a.secret_stdin)
    say(f"source {name}: {LABEL[a.kind]} {a.user}@{a.host}:{a.port}/{a.database} (sslmode={a.sslmode})")
    ips = resolve(a.host)
    say(f"  resolves (inside the cluster) to {', '.join(ips)}")
    apply_source_policy(name, ips, a.port)
    say(f"  NetworkPolicy outside-source-{name}: notebooks, pipeline runs, CloudBeaver and widgets may reach "
        f"{', '.join(ips)}:{a.port}")
    time.sleep(3)   # let the policy reach the nodes before the probe connects
    cfg = {"host": a.host, "port": a.port, "database": a.database, "username": a.user,
           "password": password, "sslmode": a.sslmode}
    res = probe(PROBE_MYSQL if a.kind == "mysql" else PROBE_POSTGRES, json.dumps(cfg))
    if res.get("error"):
        if not a.keep_on_failure:
            b.run(["kubectl", "-n", "vetinari", "delete", "networkpolicy", f"outside-source-{name}", "--ignore-not-found"])
        raise b.CommandError(f"connecting from the cluster failed: {res['error']}\n  -> {explain(res['error'])}"
                             + ("" if a.keep_on_failure else "\n  (nothing was saved)"))
    say(f"  connected in {res['connect_ms']} ms as {res['user']} ({LABEL[a.kind]} {res['version']}, "
        f"TLS {'on' if res['tls'] else 'OFF'})")
    readable = ", ".join(f"{s} ({n})" for s, n in res["readable"].items()) or "nothing yet"
    say(f"  readable tables by schema: {readable}")
    if res["can_create"] or res["writable_tables"]:
        say(f"  WARNING: this login is not read-only (CREATE on the database: {res['can_create']}, "
            f"writable tables: {res['writable_tables']}). Ask for a read-only login before a demo.")
    else:
        say("  read-only: yes (no CREATE on the database, no writable tables)")
    b.kv_put(f"playground/sources/{name}", {"kind": a.kind, "description": a.description or "", **cfg,
                                            "port": str(a.port)})
    reg = mirror()
    reg["sources"][name] = {"kind": a.kind, "host": a.host, "port": a.port, "database": a.database,
                            "username": a.user, "sslmode": a.sslmode, "ips": ips,
                            "description": a.description or "", "added": time.strftime("%Y-%m-%d %H:%M")}
    save_mirror(reg)
    say(f"  saved: kv/playground/sources/{name} (people, pipelines, apps and widgets can read it)")
    say(f'\n  In a notebook:  source_creds("{name}").url  (SQLAlchemy)'
        + ('   .dsn  (psycopg, DuckDB ATTACH)' if a.kind == "postgres" else '   (pandas.read_sql, dlt; query() in widgets)'))


def cmd_add_store(a: argparse.Namespace) -> None:
    name = validate(a.name, "store")
    endpoint = (a.endpoint or f"https://s3.{a.region}.amazonaws.com").rstrip("/")
    host = endpoint.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]
    in_cluster = host.endswith(".svc") or host.endswith(".svc.cluster.local")
    if not endpoint.startswith("https://") and not (in_cluster and endpoint.startswith("http://")):
        raise SystemExit("--endpoint must be an https:// URL (outside stores are reached over TLS; "
                         "plain http only for in-cluster *.svc test endpoints)")
    if not a.access_key_id and not a.anonymous:
        # No key: a bucket that allows reading without credentials.
        say("no --access-key-id: registering the store without keys (anonymous reads)")
        a.anonymous = True
    if a.anonymous and a.access_key_id:
        raise SystemExit("give either --access-key-id or --anonymous, not both")
    secret = "" if a.anonymous else read_secret(f"Secret access key for {a.access_key_id}: ", a.secret_stdin)
    if not a.url_style:
        # AWS wants bucket.host; MinIO, SeaweedFS, Ceph and most other
        # S3-compatible servers serve host/bucket (one name, one certificate).
        a.url_style = "vhost" if host.endswith(".amazonaws.com") else "path"
    entry = {"kind": "s3", "endpoint": endpoint, "region": a.region, "bucket": a.bucket,
             "prefix": (a.prefix or "").strip("/"), "url_style": a.url_style, "anonymous": a.anonymous}
    hosts = store_hosts(entry)
    say(f"store {name}: s3://{a.bucket}/{entry['prefix']} at {endpoint}, {a.url_style} style "
        f"({'no keys' if a.anonymous else a.access_key_id})")
    reg = mirror()
    previous = reg["stores"].get(name)
    reg["stores"][name] = {**entry, "hosts": hosts, "description": a.description or "",
                           "added": time.strftime("%Y-%m-%d %H:%M")}
    apply_allowlist(reg)
    say(f"  egress proxy allows: {', '.join(hosts)}")
    creds = {} if a.anonymous else {"access_key_id": a.access_key_id, "secret_access_key": secret}
    res = probe(PROBE_S3, json.dumps({**entry, **creds, "proxy": PROXY}))
    if res.get("error"):
        if previous is None:
            reg["stores"].pop(name)
        else:
            reg["stores"][name] = previous
        apply_allowlist(reg)
        raise b.CommandError(f"listing the bucket from the cluster failed: {res['error']}\n"
                             f"  -> {explain(res['error'])}\n  (nothing was saved)")
    fmts = ", ".join(f"{k} {v}" for k, v in sorted(res["formats"].items())) or "no files at this level"
    say(f"  listed {res['entries']} entries ({fmts}): {', '.join(res['sample'])}")
    b.kv_put(f"playground/stores/{name}", {**entry, **creds, "description": a.description or "",
                                           "anonymous": a.anonymous})
    save_mirror(reg)
    say(f"  saved: kv/playground/stores/{name} (people, pipelines, apps and widgets can read it)")
    say(f'\n  In a notebook:  s3_setup(con, store="{name}"); con.sql(f"SELECT * FROM \'{{store_path("{name}", "*.parquet")}}\'")')


def cmd_remove(a: argparse.Namespace, kind: str) -> None:
    name = validate(a.name, kind)
    reg = mirror()
    folder = "sources" if kind == "source" else "stores"
    gone = reg[folder].pop(name, None)
    if b.kv_get(f"playground/{folder}/{name}") is not None:
        b.kv_delete(f"playground/{folder}/{name}")
        say(f"kv/playground/{folder}/{name}: deleted")
    if kind == "source":
        b.run(["kubectl", "-n", "vetinari", "delete", "networkpolicy", f"outside-source-{name}", "--ignore-not-found"])
        say(f"NetworkPolicy outside-source-{name}: deleted")
    save_mirror(reg)
    if kind == "store" and apply_allowlist(reg):
        say("egress proxy allow-list updated")
    say(f"{kind} {name}: {'removed' if gone else 'was not registered'}")


def readd_command(kind: str, name: str, s: dict) -> str:
    """The command that registers a source or store again (its secret is asked for at the prompt)."""
    if kind == "source":
        k = s.get("kind", "postgres")
        extra = (f" --kind {k}" if k != "postgres" else "")
        extra += (f" --port {s['port']}" if s.get("port") and int(s["port"]) != DEFAULT_PORT.get(k) else "")
        extra += (f" --sslmode {s['sslmode']}" if s.get("sslmode", "require") != "require" else "")
        return f"task ctl -- add-source {name} --host {s['host']} --database {s['database']} --user {s['username']}{extra}"
    extra = f" --endpoint {s['endpoint']}" if s.get("endpoint") else f" --region {s.get('region', 'us-east-1')}"
    extra += f" --prefix {s['prefix']}" if s.get("prefix") else ""
    return f"task ctl -- add-store {name} --bucket {s['bucket']}{extra} --access-key-id <key id>"


def missing_logins(reg: dict) -> list[tuple[str, str, dict]]:
    """Sources and stores whose login or keys OpenBao doesn't have (never stored, or lost with its data)."""
    out = [("source", n, s) for n, s in sorted(reg["sources"].items()) if b.kv_get(f"playground/sources/{n}") is None]
    out += [("store", n, s) for n, s in sorted(reg["stores"].items()) if b.kv_get(f"playground/stores/{n}") is None]
    return out


def restore_keyless_stores(reg: dict) -> None:
    """A store read without keys has no secret: its OpenBao entry is put back from the mirror."""
    for kind, name, s in missing_logins(reg):
        if kind == "store" and s.get("anonymous"):
            fields = ("kind", "endpoint", "region", "bucket", "prefix", "url_style", "description")
            b.kv_put(f"playground/stores/{name}", {**{f: s.get(f, "") for f in fields}, "kind": "s3", "anonymous": True})
            say(f"store {name}: restored to OpenBao (read without keys)")


def cmd_sources(a: argparse.Namespace) -> None:
    reg = mirror()
    if getattr(a, "check", False):
        missing = missing_logins(reg)
        if not missing:
            say(f"outside logins: all {len(reg['sources']) + len(reg['stores'])} present in OpenBao")
            return
        say("OpenBao has no login for these (registered, but their passwords or keys were never stored, or were lost with its data).")
        say("Notebooks, pipelines and widgets can't read them until they are added again, with the password or key:\n")
        for kind, name, s in missing:
            say("  " + readd_command(kind, name, s))
        say("\nThen run `playgroundctl sources --check` again.")
        raise SystemExit(1)
    if not reg["sources"] and not reg["stores"]:
        say("no outside sources or stores registered (playgroundctl add-source / add-store)")
        return
    for name, s in sorted(reg["sources"].items()):
        has = b.kv_get(f"playground/sources/{name}") is not None
        say(f"source {name:16} {s.get('kind', 'postgres'):8} {s['username']}@{s['host']}:{s['port']}/{s['database']}  "
            f"{'ok' if has else 'LOGIN MISSING (OpenBao restarted): run add-source again'}")
    for name, s in sorted(reg["stores"].items()):
        has = b.kv_get(f"playground/stores/{name}") is not None
        say(f"store  {name:16} s3://{s['bucket']}/{s.get('prefix', '')} at {s['endpoint']}  "
            f"{'ok' if has else 'KEYS MISSING (OpenBao restarted): run add-store again'}")


def cmd_sync(_: argparse.Namespace) -> None:
    """Re-resolve the sources' addresses (managed databases move) and rewrite
    the policies and the proxy's allow-list from the registry."""
    reg = mirror()
    for name, s in sorted(reg["sources"].items()):
        try:
            ips = resolve(s["host"])
        except b.CommandError as e:
            say(f"source {name}: {e} (policy kept as it was)")
            continue
        apply_source_policy(name, ips, int(s["port"]))
        if ips != s.get("ips"):
            say(f"source {name}: addresses changed {s.get('ips')} -> {ips}")
            s["ips"] = ips
        else:
            say(f"source {name}: {', '.join(ips)}")
    save_mirror(reg)
    say("egress proxy allow-list: " + ("updated" if apply_allowlist(reg) else "unchanged"))
    restore_keyless_stores(reg)


def add_parsers(sub) -> None:
    sp = sub.add_parser("add-source", help="register an outside Postgres or MySQL database (read-only login)")
    sp.add_argument("name")
    sp.add_argument("--kind", default="postgres", choices=sorted(DEFAULT_PORT))
    sp.add_argument("--host", required=True)
    sp.add_argument("--port", type=int, default=0, help="default 5432 (Postgres) or 3306 (MySQL)")
    sp.add_argument("--database", required=True)
    sp.add_argument("--user", required=True)
    sp.add_argument("--sslmode", default="require", choices=["disable", "prefer", "require", "verify-ca", "verify-full"])
    sp.add_argument("--description", default="")
    sp.add_argument("--secret-stdin", action="store_true", help="read the password from stdin instead of a prompt")
    sp.add_argument("--keep-on-failure", action="store_true", help="keep the network policy if the probe fails")
    sp.set_defaults(fn=cmd_add_source)

    sp = sub.add_parser("add-store", help="register an outside S3-compatible bucket")
    sp.add_argument("name")
    sp.add_argument("--bucket", required=True)
    sp.add_argument("--endpoint", help="https URL (default: AWS S3 in --region)")
    sp.add_argument("--region", default="us-east-1")
    sp.add_argument("--prefix", default="")
    sp.add_argument("--url-style", default="", choices=["vhost", "path"],
                    help="bucket.host (vhost) or host/bucket (path); default vhost for AWS, path otherwise")
    sp.add_argument("--access-key-id", default="", help="omit for a bucket that allows reading without keys")
    sp.add_argument("--anonymous", action="store_true", help="no keys (the default without --access-key-id)")
    sp.add_argument("--description", default="")
    sp.add_argument("--secret-stdin", action="store_true", help="read the secret key from stdin instead of a prompt")
    sp.set_defaults(fn=cmd_add_store)

    for kind in ("source", "store"):
        sp = sub.add_parser(f"remove-{kind}", help=f"unregister an outside {kind}")
        sp.add_argument("name")
        sp.set_defaults(fn=lambda a, k=kind: cmd_remove(a, k))
    sp = sub.add_parser("sources", help="list outside sources and stores")
    sp.add_argument("--check", action="store_true",
                    help="exit 1, with the commands to run, if OpenBao has lost any of their logins")
    sp.set_defaults(fn=cmd_sources)
    sub.add_parser("sync-outside", help="re-resolve addresses; rewrite policies and the proxy allow-list") \
        .set_defaults(fn=cmd_sync)
