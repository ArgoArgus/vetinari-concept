"""Map tiles: a registered dataset's tiles (and one point), and a tile server's tiles through the tile gateway
(a tenant's own query, tilegate.py) or for a private server that has no address outside the cluster; for embeds
and for the gallery's previews."""

from __future__ import annotations

import asyncio

from starlette.requests import Request
from starlette.responses import Response

from .. import tilegate
from .access import _preview_scope, _public_gate, _tenant
from .core import (DATASET_RESERVED, DATASET_TTL, DOMAIN, KEY_TILE_RATE, TILE_RATE, ApiError, _api, _cors, _json,
                   _revision, dataset_tiles, log, tiles_cache)

@_api(gallery=False)
async def api_tiles(request: Request):
    """A tenant map's tiles: the tile server's answer to the tenant's own query (tilegate.py). Or, for server
    "curated", a registered dataset's tile, for any embed whose key may show the widget named in ?w=."""
    if request.path_params.get("server", "curated") == "curated":
        widget = request.query_params.get("w")
        if not widget:
            raise ApiError("param_invalid", 400, "dataset tiles name the widget that shows them (?w=<widget>)")
        embed, origin = await _public_gate(request, widget, rate=TILE_RATE, key_rate=KEY_TILE_RATE, bucket=":tiles")
        scope = await _tenant(request, embed)
        return await _dataset_response(request, await _revision(None), scope, origin)
    # A private tile server (add-tiles --upstream) has no address outside the cluster: every embed's map gets its
    # tiles here, named by the widget that shows them (?w=), which the key (and a tenant's grants) must allow.
    private = await _private_server(request.path_params["server"])
    widget = request.query_params.get("w")
    if private and not widget:
        raise ApiError("param_invalid", 400, "a private tile server's tiles name the widget that shows them (?w=)")
    embed, origin = await _public_gate(request, widget if private else None, rate=TILE_RATE,
                                       key_rate=KEY_TILE_RATE, bucket=":tiles")
    scope = await _tenant(request, embed)
    if scope is None and not private:
        raise ApiError("not_found", 404, "the tile gateway serves tenant embeds; other maps load tiles directly")
    if scope is not None and private and not scope.allows_widget(widget):
        raise ApiError("widget_not_granted", 403, f"the tenant isn't granted {widget!r}")
    params = {k: v for k, v in request.query_params.items() if k not in ("key", "w")}
    return await _tile_response(request.path_params, params, scope, origin, await _revision(None))


async def _private_server(name: str) -> bool:
    from playground_helpers import tile_servers

    return bool((await asyncio.to_thread(tile_servers)).get(name, {}).get("private"))


def _dataset_query(request: Request, ds, scope) -> tuple[dict, list, str | None]:
    """(filters, fields, colour property) from a dataset tile request: only the dataset's declared filters and
    properties, values bound later; a tenant's scope is forced onto the dataset's declared columns."""
    filters: dict[str, list] = {}
    for k in request.query_params:
        if k in DATASET_RESERVED:
            continue
        if k not in ds.filters:
            raise ApiError("param_invalid", 400, f"{ds.name} can't be filtered on {k!r} (its filters: "
                                                 f"{', '.join(ds.filters) or 'none'})")
        filters[k] = [v for v in request.query_params.getlist(k) if v != ""]
    fields = [f for f in (request.query_params.get("f") or "").split(",") if f]
    color = request.query_params.get("c") or None
    bad = sorted({c for c in [*fields, *([color] if color else [])] if c not in ds.fields})
    if bad:
        raise ApiError("param_invalid", 400, f"{ds.name} has no property {', '.join(bad)}")
    if scope is not None:
        dims = dict(ds.tenant_scope)
        if not dims:
            raise ApiError("dataset_not_for_tenants", 403, f"dataset {ds.name} declares no tenant scope "
                           "(dataset(..., tenant_scope={...})), so tenant embeds can't show it")
        for dim, col in dims.items():
            values = list(scope.values(dim))
            if "*" in values:
                continue
            if not values:
                raise ApiError("out_of_scope", 403, f"the tenant has no grant of {dim}")
            asked = filters.get(col)
            filters[col] = [v for v in asked if v in values] if asked else values
            if not filters[col]:
                raise ApiError("out_of_scope", 403, f"{col}: not in the tenant's {dim}")
    return filters, fields, color


async def _dataset_response(request: Request, rev, scope, origin: str | None, *, gallery: bool = False) -> Response:
    """A registered dataset's tile (z/x/y) or one point (feature/<id>, for a click at low zoom), gzipped."""
    from playground_helpers.widgets import _datasets

    p = request.path_params
    ds = rev.datasets.get(p["source"])
    if ds is None:
        raise ApiError("not_found", 404, f"no dataset {p['source']!r} at {rev.ref} (dataset(...) in widgets/datasets.py)")
    filters, fields, color = _dataset_query(request, ds, scope)
    try:
        t = await asyncio.to_thread(_datasets.tiler, ds)
    except _datasets.WidgetError as e:
        raise ApiError("source_unavailable", 503, str(e), source="curated") from None
    except Exception as e:
        log.warning("dataset %s: %r", ds.name, e)
        raise ApiError("source_unavailable", 503, f"dataset {ds.name} can't be read right now", source="curated") from None
    if "fid" in p:
        row = await asyncio.to_thread(t.feature, int(p["fid"]), filters)
        if row is None:
            raise ApiError("not_found", 404, f"no point {p['fid']} in {ds.name}")
        resp = _json({k: v for k, v in row.items() if k in ds.fields})
    else:
        try:
            z, x, y = int(p["z"]), int(p["x"]), int(p["y"])
        except ValueError:
            raise ApiError("param_invalid", 400, "z, x and y are whole numbers") from None
        key = (ds, t.version, z, x, y, tuple((k, tuple(v)) for k, v in sorted(filters.items())), tuple(fields), color)

        async def compute():
            import gzip

            try:
                body = await asyncio.to_thread(t.tile, z, x, y, filters, fields, color)
            except _datasets.WidgetError as e:
                raise ApiError("param_invalid", 400, str(e)) from None
            return (gzip.compress(body, 6), len(body)), DATASET_TTL

        (body, raw), _ = await dataset_tiles.get_or_compute(key, compute)
        resp = Response(body, media_type="application/vnd.mapbox-vector-tile",
                        headers={"Content-Encoding": "gzip", "X-Tile-Bytes": str(raw)})
    resp.headers["Cache-Control"] = "private, max-age=60"
    if gallery:      # a notebook preview (another *.<domain> page) asks with the viewer's sign-in
        o = request.headers.get("origin") or ""
        if o.startswith("https://") and o.endswith("." + DOMAIN):
            resp.headers["Access-Control-Allow-Origin"] = o
            resp.headers["Access-Control-Allow-Credentials"] = "true"
            resp.headers["Vary"] = "Origin"
        return resp
    resp = _cors(resp, origin)
    resp.headers["Vary"] = "Origin, Authorization"
    return resp


async def _tile_response(p: dict, params: dict, scope, origin: str | None, rev) -> Response:
    """One tile for a tenant's scope (tilegate.py decides what is asked of the tile server, by the revision's
    tile_scope for the source); without a scope (staff, an unscoped embed of a private server's tiles), the
    query as asked."""
    from playground_helpers import tile_servers

    servers = await asyncio.to_thread(tile_servers)
    server = servers.get(p["server"])
    if server is None:
        raise ApiError("not_found", 404, f"no tile server {p['server']!r}")
    try:
        query = (dict(sorted(params.items())) if scope is None
                 else tilegate.scoped_query(rev.tile_scopes.get(f"{p['server']}/{p['source']}"), params, scope))
        z, x, y = int(p["z"]), int(p["x"]), int(p["y"])
    except tilegate.Refused as e:
        raise ApiError(e.code, e.status, e.message) from None
    except ValueError:
        raise ApiError("param_invalid", 400, "z, x and y are whole numbers") from None
    # Keyed by what is sent, not by tenant: two tenants whose scopes produce the same query share tiles.
    key = (p["server"], p["source"], z, x, y, tuple(query.items()))

    async def compute():
        try:
            status, body, ctype = await tilegate.fetch(server, p["source"], z, x, y, query)
        except Exception as e:
            log.warning("tile %s/%s/%s/%s: %r", p["source"], z, x, y, e)
            raise ApiError("source_unavailable", 503, "the tile server can't be reached", source=p["server"]) from None
        if status >= 400:
            log.warning("tile server answered %s for %s %s", status, p["source"], query)
            raise ApiError("source_unavailable", 502, f"the tile server answered {status}", source=p["server"])
        return (status, body, ctype), tilegate.TILE_TTL

    (status, body, ctype), _ = await tiles_cache.get_or_compute(key, compute)
    resp = Response(body, status_code=status, media_type=ctype)
    resp.headers["Cache-Control"] = "private, max-age=300"
    resp = _cors(resp, origin)
    resp.headers["Vary"] = "Origin, Authorization"
    return resp


@_api(gallery=True)
async def g_tiles(request: Request):
    """A gallery tenant preview's map tiles: the tile gateway's rules for the previewed tenant (?_tenant=),
    for signed-in staff."""
    scope = await _preview_scope(request)
    if request.path_params.get("server", "curated") == "curated":     # any preview, on any branch (?_ref=)
        return await _dataset_response(request, await _revision(request.query_params.get("_ref")), scope, None,
                                       gallery=True)
    if scope is None and not await _private_server(request.path_params["server"]):
        raise ApiError("not_found", 404, "gallery tiles are for previews as a tenant (?_tenant=...) and private "
                                         "tile servers")
    params = {k: v for k, v in request.query_params.items() if k not in ("_tenant", "_ref", "w", "_dash")}
    return await _tile_response(request.path_params, params, scope, None,
                                await _revision(request.query_params.get("_ref")))
