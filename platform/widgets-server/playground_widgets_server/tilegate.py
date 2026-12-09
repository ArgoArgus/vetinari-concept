"""The tile gateway: a tenant's map asks this server for tiles, never the tile
server, and the tenant's entitlements decide the tile server's query
parameters, whatever the page asks for.

Only Martin's function sources below are served (raw table sources such as
`locations` or `customer_locations` never are), and only with the parameters
Martin documents for them. Then, from the tenant's scope:

- locations (dots and heatmap): admin_0 is the tenant's country (forced when
  it has one; with several, the page must name one of them); admin_1 likewise
  when the tenant is limited to provinces; outlet_type, when the page sends
  one, must be one of the tenant's location types.
- boundaries: country forced the same way.

What it can't force: Martin takes one outlet_type per request, so a tenant
limited to some location types still sees the others in a map that doesn't
filter by type (and below z13 the heatmap's cells are counts over every type
in the tenant's area). That is a policy decision, recorded in DEMO.md.
"""

from __future__ import annotations

import logging
from urllib.parse import urlencode, urlsplit

import httpx

log = logging.getLogger("widgets.tiles")

LOCATIONS = ("admin_0", "admin_1", "admin_2", "admin_3", "outlet_category", "outlet_type",
             "outlet_consumption_type", "verification_status", "product_category", "product_sub_category", "product")
SOURCES = {
    "locations_tile": LOCATIONS,
    "locations_heatmap_tile": LOCATIONS,
    "boundaries_africa_tile": ("country", "parent_id", "admin_level", "matched_place_name"),
}
TILE_TTL = 300.0
_client: httpx.AsyncClient | None = None


class Refused(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _one_of(name: str, given: str | None, allowed: list[str], what: str) -> str:
    """The value to send for a scoped parameter: the tenant's only value, or the page's if it is one of them."""
    if len(allowed) == 1:
        return allowed[0]
    if given in allowed:
        return given
    raise Refused(403, "out_of_scope", f"{name}: choose one of the tenant's {what}")


def scoped_query(source: str, params: dict, scope) -> dict:
    """The query to send to the tile server for this tenant, or Refused."""
    allowed = SOURCES.get(source)
    if allowed is None:
        raise Refused(404, "not_found", f"no tile source {source!r}")
    unknown = sorted(set(params) - set(allowed))
    if unknown:
        raise Refused(400, "param_invalid", f"{source} doesn't take {', '.join(unknown)}")
    q = {k: v for k, v in params.items() if v not in (None, "")}
    names = [scope.country_names[c] for c in scope.countries if c in scope.country_names]
    if "*" not in scope.countries:
        if not names:
            raise Refused(403, "out_of_scope", "the tenant has no countries")
        key = "country" if source == "boundaries_africa_tile" else "admin_0"
        q[key] = _one_of(key, q.get(key), names, "countries")
    if source != "boundaries_africa_tile":
        if scope.admin_1:
            q["admin_1"] = _one_of("admin_1", q.get("admin_1"), list(scope.admin_1), "provinces")
        if q.get("outlet_type") and "*" not in scope.location_types and q["outlet_type"] not in scope.location_type_names:
            raise Refused(403, "out_of_scope", "outlet_type: not one of the tenant's location types")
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
    url = f"{server['url'].rstrip('/')}/{source}/{z}/{x}/{y}" + (f"?{urlencode(query)}" if query else "")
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


def for_preview(layout: dict, public_url: str, tenant: str, ref: str | None = None) -> dict:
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
                + ("&_ref=" + quote(ref, safe="") if ref and t.startswith(base + GATEWAY_PATH + "curated/") else "")
                if t.startswith(base + GATEWAY_PATH) else t
                for t in overlay.get("tiles", [])]
    return out


def datasets_for_gallery(layout: dict, public_url: str, ref: str | None) -> dict:
    """A copy of a render whose dataset tiles (Tiles("curated", ...)) come from the gallery's tile route, for
    signed-in staff, from the previewed revision (?_ref=), instead of the public route (which needs an embed key)."""
    import copy
    from urllib.parse import quote

    base = public_url.rstrip("/")
    public, gallery = base + GATEWAY_PATH + "curated/", base + PREVIEW_PATH + "curated/"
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
