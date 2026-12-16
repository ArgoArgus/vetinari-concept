"""The tile gateway: a tenant's map asks this server for tiles, never the tile
server, and the tenant's grants decide the tile server's query parameters,
whatever the page asks for.

What a tenant may ask of a tile server is declared in the projects repository,
per source, with tile_scope(server, source, params=..., force=..., check=...)
(playground_helpers.widgets._scope). A source without one is not served to
tenant embeds. For one that has one:

- only its `params`, `force` and `check` parameters are sent; any other is refused;
- each `force` parameter is set from the tenant's grants of its dimension: the
  tenant's value when it has one; when it has several, the page's choice if it
  is one of them (else refused); the page's own value when it is granted "*";
  refused when the tenant has no grant of that dimension;
- each `check` parameter, when the page sends it, must be a granted value.

What it can't force is up to the tile source: a source that takes one value per
parameter can't be limited to several at once, and aggregate tiles (heatmaps)
count whatever the source counts. That is for the tile_scope's author to weigh.
"""

from __future__ import annotations

import logging
from urllib.parse import urlencode, urlsplit

import httpx

log = logging.getLogger("widgets.tiles")

TILE_TTL = 300.0
_client: httpx.AsyncClient | None = None


class Refused(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def scoped_query(rule, params: dict, scope) -> dict:
    """The query to send to the tile server for this tenant under `rule` (a TileScope, or None when the
    source has none), or Refused."""
    if rule is None:
        raise Refused(404, "not_found", "this tile source isn't open to tenant embeds (no tile_scope for it)")
    force, check = dict(rule.force), dict(rule.check)
    unknown = sorted(set(params) - set(rule.params) - set(force) - set(check))
    if unknown:
        raise Refused(400, "param_invalid", f"{rule.source} doesn't take {', '.join(unknown)}")
    q = {k: v for k, v in params.items() if v not in (None, "")}
    for param, dim in force.items():
        values = list(scope.values(dim))
        if "*" in values:
            continue
        if not values:
            raise Refused(403, "out_of_scope", f"the tenant has no grant of {dim}")
        if len(values) == 1:
            q[param] = values[0]
        elif q.get(param) not in values:
            raise Refused(403, "out_of_scope", f"{param}: choose one of the tenant's {dim} values")
    for param, dim in check.items():
        if param in q and not scope.allows(dim, q[param]):
            raise Refused(403, "out_of_scope", f"{param}: not one of the tenant's {dim} values")
    return dict(sorted(q.items()))


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0),
                                    limits=httpx.Limits(max_connections=32, max_keepalive_connections=16))
    return _client


async def fetch(server: dict, source: str, z: int, x: int, y: int, query: dict) -> tuple[int, bytes, str]:
    """GET one tile from the tile server: (status, body, content type). A server registered with an
    address (playgroundctl add-tiles --ip) is reached at that address with its own name for TLS."""
    # A private server (add-tiles --upstream) is reached at its in-cluster address; it has no other.
    base = server.get("upstream") or server["url"]
    url = f"{base.rstrip('/')}/{source}/{z}/{x}/{y}" + (f"?{urlencode(query)}" if query else "")
    parts = urlsplit(url)
    headers, extensions = {}, {}
    if server.get("ip"):
        headers["Host"] = parts.netloc
        extensions["sni_hostname"] = parts.hostname
        url = url.replace(f"//{parts.netloc}", f"//{server['ip']}" + (f":{parts.port}" if parts.port else ""), 1)
    r = await client().get(url, headers=headers, extensions=extensions)
    return r.status_code, r.content, r.headers.get("content-type", "application/x-protobuf")


GATEWAY_PATH = "/api/v1/tiles/"
PREVIEW_PATH = "/gallery-api/v1/tiles/"


def for_preview(layout: dict, public_url: str, tenant: str, ref: str | None = None, dash: str | None = None) -> dict:
    """A copy of a tenant render, for the gallery's preview as `tenant`, whose map tiles come from the
    gallery's tile route (signed-in staff) instead of the public gateway, which needs an embed key and a
    tenant token that the gallery page doesn't have. The same rules apply on both routes."""
    import copy
    from urllib.parse import quote

    base = public_url.rstrip("/")
    out = copy.deepcopy(layout)           # renders are cached: never change the cached one
    for block in out.get("blocks", []):
        for overlay in block.get("overlays") or ():
            overlay["tiles"] = [
                base + PREVIEW_PATH + t[len(base + GATEWAY_PATH):] + ("&" if "?" in t else "?") + "_tenant=" + quote(tenant, safe="")
                + ("&_ref=" + quote(ref, safe="") if ref else "") + ("&_dash=" + quote(dash, safe="") if dash else "")
                if t.startswith(base + GATEWAY_PATH) else t
                for t in overlay.get("tiles", [])]
    return out


def for_gallery(layout: dict, public_url: str, ref: str | None) -> dict:
    """A copy of a render whose tiles that come through this server (datasets, Tiles("curated", ...), and private
    tile servers) come from the gallery's tile route, for signed-in staff, from the previewed revision (?_ref=),
    instead of the public route (which needs an embed key)."""
    import copy
    from urllib.parse import quote

    base = public_url.rstrip("/")
    public, gallery = base + GATEWAY_PATH, base + PREVIEW_PATH
    if not any(t.startswith(public) for b in layout.get("blocks", []) for o in b.get("overlays") or ()
               for t in o.get("tiles", [])):
        return layout
    out = copy.deepcopy(layout)           # renders are cached: never change the cached one
    for block in out.get("blocks", []):
        for overlay in block.get("overlays") or ():
            overlay["tiles"] = [gallery + t[len(public):] + (("&" if "?" in t else "?") + "_ref=" + quote(ref, safe="")
                                                             if ref else "")
                                if t.startswith(public) else t for t in overlay.get("tiles", [])]
    return out
