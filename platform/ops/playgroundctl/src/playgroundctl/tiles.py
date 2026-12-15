"""Tile servers: vector tiles (any TileJSON server, such as Martin) that maps in
notebooks, apps and widgets may draw.

    playgroundctl add-tiles <name> --url https://tiles.example.com [--ip 10.0.0.12] [--description TEXT]
    playgroundctl add-tiles <name> --upstream http://martin.<ns>.svc:3000   a private server, in the cluster
    playgroundctl tiles                 what is registered, with each server's tile sources
    playgroundctl remove-tiles <name>
    playgroundctl sync-tiles            restore OpenBao from the mirror (should it lose its data)

A tile server is a kind of outside source that mostly the viewer's browser
reads: it needs no login. The platform keeps its URL and catalog (which tile
sources it has and their layer names), in OpenBao at kv/playground/public/tiles,
which every identity may read (like the Mapbox token), and in the ConfigMap
data/tile-servers. Its host goes on the egress proxy's allow-list, so notebooks
reach it too (pictures of map widgets, tiles read in Python), and the widget
server's tile gateway gets a network rule for tenant maps.

The catalog is read from this workstation when the server is registered. A server
on private DNS that this workstation (WSL) can't resolve takes --ip, the address
the office DNS gives it (browsers resolve it themselves).

A private tile server (--upstream) runs in the cluster and has no address outside
it: nobody reaches it but the widget server, which serves its tiles to every map
(tenants with their grants forced by the source's tile_scope, unscoped embeds for
the widgets their key may show, signed-in staff in the gallery). Its catalog is
read from inside the widget server's pod, and it needs a NetworkPolicy letting the
widget server in (the chart that runs it brings one).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from urllib.parse import urlsplit

from . import backends as b

KV = "playground/public/tiles"
MIRROR = ("vetinari", "tile-servers")
NAME = re.compile(r"^[a-z][a-z0-9-]{1,40}$")


def say(msg: str) -> None:
    print(msg, flush=True)


def mirror() -> dict:
    p = b.run(["kubectl", "-n", MIRROR[0], "get", "configmap", MIRROR[1], "-o", "jsonpath={.data.servers}"], check=False)
    if p.returncode != 0 or not p.stdout.strip():
        return {}
    return json.loads(p.stdout)


def save(servers: dict) -> None:
    b.kv_put(KV, {"servers": servers} if servers else {"servers": {}})
    cm = {"apiVersion": "v1", "kind": "ConfigMap",
          "metadata": {"name": MIRROR[1], "namespace": MIRROR[0],
                       "labels": {"app.kubernetes.io/managed-by": "playgroundctl"}},
          "data": {"servers": json.dumps(servers, indent=2, sort_keys=True)}}
    b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(cm))
    apply_gateway_policy(servers)
    apply_proxy_allowlist(servers)


def apply_proxy_allowlist(servers: dict) -> None:
    from . import outside
    if outside.apply_allowlist(outside.mirror(), servers):
        say("  egress proxy allow-list updated: " + (", ".join(sorted(outside.tile_hosts(servers))) or "no tile servers"))


def apply_gateway_policy(servers: dict) -> None:
    """Tenant maps get their tiles through the widget server's tile gateway, which then needs to reach the tile
    servers (by the address given with --ip): one NetworkPolicy for the widget server, rewritten on every change."""
    rules = []
    for s in servers.values():
        if s.get("ip"):
            parts = urlsplit(s["url"])
            port = parts.port or (443 if parts.scheme == "https" else 80)
            rules.append({"to": [{"ipBlock": {"cidr": f"{s['ip']}/32"}}], "ports": [{"port": port, "protocol": "TCP"}]})
    policy = {"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
              "metadata": {"name": "tile-gateway-egress", "namespace": "vetinari",
                           "labels": {"app.kubernetes.io/managed-by": "playgroundctl"}},
              "spec": {"podSelector": {"matchLabels": {"app.kubernetes.io/name": "widgets"}},
                       "policyTypes": ["Egress"], "egress": rules}}
    if rules:
        b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(policy))
    else:
        b.run(["kubectl", "-n", "vetinari", "delete", "networkpolicy", "tile-gateway-egress", "--ignore-not-found"])


def fetch_json(url: str, ip: str | None) -> dict:
    """GET url (with curl, so --ip can pin the address and keep TLS checks)."""
    args = ["curl", "-sS", "-m", "30", "--fail"]
    if ip:
        host = urlsplit(url).hostname
        port = urlsplit(url).port or 443
        args += ["--resolve", f"{host}:{port}:{ip}"]
    p = subprocess.run([*args, url], capture_output=True, text=True)
    if p.returncode != 0:
        hint = "" if ip else " (a server on private DNS needs --ip <address>)"
        raise b.CommandError(f"can't read {url}: {p.stderr.strip()[-200:]}{hint}")
    return json.loads(p.stdout)


def catalog(url: str, ip: str | None) -> dict:
    """{source: {"layers": [...], "description": ..., "minzoom", "maxzoom"}} from the server."""
    cat = fetch_json(f"{url}/catalog", ip)
    names = sorted((cat.get("tiles") or cat).keys())
    out = {}
    for name in names:
        try:
            tj = fetch_json(f"{url}/{name}", ip)
        except b.CommandError as e:
            say(f"  {name}: skipped ({e})")
            continue
        out[name] = {"layers": [layer["id"] for layer in tj.get("vector_layers", [])],
                     "fields": sorted({f for layer in tj.get("vector_layers", []) for f in layer.get("fields", {})}),
                     "description": (tj.get("description") or "").split(". ")[0][:200],
                     "minzoom": tj.get("minzoom"), "maxzoom": tj.get("maxzoom"), "bounds": tj.get("bounds")}
    return out


# The catalog of a private server, read where the widget server stands (stdin: the URL).
_INSIDE_FETCH = r"""
import sys, urllib.request
print(urllib.request.urlopen(sys.stdin.read().strip(), timeout=30).read().decode())
"""


def fetch_inside(url: str) -> dict:
    p = b.run(["kubectl", "-n", "vetinari", "exec", "-i", "deploy/widgets", "--", "python", "-c", _INSIDE_FETCH],
              stdin=url, check=False)
    if p.returncode != 0:
        raise b.CommandError(f"the widget server can't read {url}: {p.stderr.strip()[-300:]} "
                             "(is the tile server up, and does a NetworkPolicy let the widget server in?)")
    return json.loads(p.stdout)


def catalog_inside(upstream: str) -> dict:
    """As catalog(), for a private server: from inside the cluster."""
    cat = fetch_inside(f"{upstream}/catalog")
    out = {}
    for name in sorted((cat.get("tiles") or cat).keys()):
        tj = fetch_inside(f"{upstream}/{name}")
        out[name] = {"layers": [layer["id"] for layer in tj.get("vector_layers", [])],
                     "fields": sorted({f for layer in tj.get("vector_layers", []) for f in layer.get("fields", {})}),
                     "description": (tj.get("description") or "").split(". ")[0][:200],
                     "minzoom": tj.get("minzoom"), "maxzoom": tj.get("maxzoom"), "bounds": tj.get("bounds")}
    return out


def private_server(name: str, upstream: str, description: str) -> dict:
    """The registry entry of a private server: no url (browsers never get one), its in-cluster upstream."""
    parts = urlsplit(upstream)
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not (host.endswith(".svc") or host.endswith(".svc.cluster.local")) \
            or parts.query:
        raise b.CommandError("--upstream must be an in-cluster service URL, http://<service>.<namespace>.svc:<port>")
    return {"url": "", "upstream": upstream.rstrip("/"), "private": True, "description": description,
            "added": time.strftime("%Y-%m-%d %H:%M")}


def cmd_add_tiles(a: argparse.Namespace) -> None:
    if not NAME.match(a.name):
        raise b.CommandError("names: lowercase letters, digits and dashes, starting with a letter")
    if bool(a.url) == bool(a.upstream):
        raise b.CommandError("give --url (a public tile server) or --upstream (a private one in the cluster)")
    if a.upstream:
        entry = private_server(a.name, a.upstream, a.description)
        say(f"reading {entry['upstream']}/catalog from inside the widget server ...")
        entry["sources"] = catalog_inside(entry["upstream"])
        if not entry["sources"]:
            raise b.CommandError(f"{entry['upstream']} lists no tile sources")
        servers = mirror()
        servers[a.name] = entry
        save(servers)
        say(f"tile server {a.name} (private): {entry['upstream']}, {len(entry['sources'])} sources: "
            f"{', '.join(entry['sources'])}")
        say("  its tiles reach browsers only through the widget server; tenants need a tile_scope(...) per source")
        return
    url = a.url.rstrip("/")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.query:
        raise b.CommandError("--url must be https://host[:port][/path] (browsers on https pages need https tiles)")
    say(f"reading {url}/catalog{' via ' + a.ip if a.ip else ''} ...")
    sources = catalog(url, a.ip)
    if not sources:
        raise b.CommandError(f"{url} lists no tile sources")
    servers = mirror()
    servers[a.name] = {"url": url, "description": a.description, "sources": sources,
                       "added": time.strftime("%Y-%m-%d %H:%M"), **({"ip": a.ip} if a.ip else {})}
    save(servers)
    say(f"tile server {a.name}: {url}, {len(sources)} sources: {', '.join(sources)}")
    say(f"  saved: kv/{KV} (every identity may read it; browsers fetch the tiles, so pages showing them need\n"
        f"  {parts.scheme}://{parts.netloc} in their CSP connect-src)")


def cmd_remove_tiles(a: argparse.Namespace) -> None:
    servers = mirror()
    if servers.pop(a.name, None) is None:
        say(f"no tile server {a.name}")
        return
    save(servers)
    say(f"tile server {a.name}: removed")


def cmd_tiles(_: argparse.Namespace) -> None:
    servers = mirror()
    if not servers:
        say("no tile servers (add one: playgroundctl add-tiles <name> --url https://...)")
    kv = (b.kv_get(KV) or {}).get("servers", {})
    for name, s in sorted(servers.items()):
        missing = "" if name in kv else "   (missing in OpenBao: run sync-tiles)"
        say(f"{name}: {s['url'] or 'private, ' + s.get('upstream', '?')}{missing}")
        for src, info in sorted(s["sources"].items()):
            say(f"  {src:28} layers {', '.join(info['layers'])}")


def cmd_sync_tiles(_: argparse.Namespace) -> None:
    servers = mirror()
    apply_gateway_policy(servers)
    apply_proxy_allowlist(servers)
    if (b.kv_get(KV) or {}).get("servers") != servers:
        b.kv_put(KV, {"servers": servers})
        say(f"tile servers: {len(servers)} restored to OpenBao")
    else:
        say(f"tile servers: {len(servers)}, OpenBao in sync")


def add_parsers(sub) -> None:
    sp = sub.add_parser("add-tiles", help="register a vector tile server (TileJSON) for maps")
    sp.add_argument("name")
    sp.add_argument("--url", help="https base URL; <url>/catalog lists its sources")
    sp.add_argument("--upstream", help="a private server: its in-cluster URL (http://<service>.<namespace>.svc:<port>)")
    sp.add_argument("--ip", help="the server's address, when this workstation can't resolve its name")
    sp.add_argument("--description", default="")
    sp.set_defaults(fn=cmd_add_tiles)
    sp = sub.add_parser("remove-tiles", help="unregister a tile server")
    sp.add_argument("name")
    sp.set_defaults(fn=cmd_remove_tiles)
    sub.add_parser("tiles", help="list tile servers and their sources").set_defaults(fn=cmd_tiles)
    sub.add_parser("sync-tiles", help="restore tile servers to OpenBao from the mirror").set_defaults(fn=cmd_sync_tiles)
