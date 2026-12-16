"""The widget server: widgets.playground.localhost.

Public (no login; an embed key and an allowed Origin):
    GET /embed.js, /static/...                       the web component and its assets
    GET /api/v1/widgets?key=                          the widgets a key may use
    GET /api/v1/widgets/{name}?key=                   one widget's parameters
    GET /api/v1/widgets/{name}/render?key=&<params>   layout JSON
    GET /api/v1/widgets/{name}/lookup/{param}?key=&q=&p.<param>= picker values (p.: what they depend on)
    GET /api/v1/tiles/{server}/{source}/{z}/{x}/{y}   tenant map tiles (tile gateway)
    GET /api/v1/dashboards?key=                       the dashboards this key (and tenant) may open
    GET /api/v1/dashboards/{name}?key=                one dashboard's published layout

    An embed marked `tenant` also needs `Authorization: Bearer <tenant token>`
    on each of these, and scopes every answer to that token's tenant
    (tenancy.py). App backends get tokens server-to-server:
    POST /api/v1/tenant-token, GET /api/v1/tenants   (X-Embed-Key + Bearer <embed secret>)

Signed in (behind oauth2-proxy; Traefik routes everything else here):
    /, /w/{name}, /docs                               the gallery
    /gallery-api/v1/...                               the same, no key, any branch (?_ref=)
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import hashlib
import logging
import os
import secrets
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .cache import TTLCache
from . import dashboards as D
from .embeds import Embeds, normalize_origin
from .pool import Busy, Crashed, Pool, Timeout
from .registry import Registry
from . import ratelimit, tilegate
from .tenancy import Tenancy, TokenError, bearer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("widgets")

HERE = Path(__file__).parent
STATIC = HERE / "static"
VENDOR = Path(os.environ.get("WIDGETS_VENDOR", "/opt/widgets-vendor"))
DOMAIN = os.environ.get("PLAYGROUND_DOMAIN", "playground.localhost")
PUBLIC_URL = os.environ.get("WIDGETS_PUBLIC_URL", f"https://widgets.{DOMAIN}").rstrip("/")
RESERVED = {"key", "_ref", "_theme", "_", "_nocache", "_tenant", "_dash"}
GITEA_PUBLIC = os.environ.get("GITEA_PUBLIC_URL", f"https://git.{DOMAIN}").rstrip("/")
LOOKUP_TIMEOUT = 8.0
ERROR_TTL = 10.0
# Rate limits, per minute: each viewer of an embedding page (its tenant token, else its address) gets
# RATE requests and TILE_RATE map tiles; all viewers of one embed key together get KEY_RATE and KEY_TILE_RATE,
# so one viewer can't use up an app's limit and one app can't use up the server.
RATE = 120
TILE_RATE = 1500      # a pan or zoom fetches dozens of tiles
KEY_RATE = 3000
KEY_TILE_RATE = 20000
VERSION = "v1"

pool = Pool()
registry = Registry(pool)
embeds = Embeds()
dashboards = D.Dashboards()
tenancy = Tenancy()
renders = TTLCache(256)
tiles_cache = TTLCache(3000)
# Dataset tiles, gzipped: low-zoom ones can be a megabyte or two, so the budget is in bytes as well.
dataset_tiles = TTLCache(4000, max_bytes=256 * 1024 * 1024, weigh=lambda v: len(v[0]) if isinstance(v, tuple) else 0)
DATASET_TTL = 600.0
DATASET_RESERVED = ("key", "w", "f", "c", "_ref", "_tenant", "_nocache")
lookups = TTLCache(512)
templates = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=select_autoescape())


# --- helpers ---------------------------------------------------------------------------

class ApiError(Exception):
    def __init__(self, code: str, status: int, message: str, **extra):
        super().__init__(message)
        self.code, self.status, self.message, self.extra = code, status, message, extra


def _error_body(e: ApiError, gallery: bool) -> dict:
    body = {"code": e.code, "message": e.message, "error_id": e.extra.get("error_id") or secrets.token_hex(4)}
    if not gallery and e.code == "widget_error":
        # A widget's own failure: its message can name tables, columns or SQL. Host pages (and their users) get
        # the id; the details are in this server's log and in the gallery.
        log.warning("widget error %s: %s", body["error_id"], e.message)
        body["message"] = f"This widget couldn't be drawn (error {body['error_id']})."
    if e.extra.get("retry_after"):
        body["retry_after"] = e.extra["retry_after"]      # seconds (embed.js waits this long, then retries)
    if e.extra.get("source"):
        body["source"] = e.extra["source"]
    if gallery and e.extra.get("traceback"):
        body["traceback"] = e.extra["traceback"]
    return body


def _cors(resp: Response, origin: str | None) -> Response:
    if origin:
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Vary"] = "Origin"
    return resp


def _params(request: Request) -> dict:
    return {k: v for k, v in request.query_params.items() if k not in RESERVED}


def _viewer(request: Request) -> str:
    """Who is asking, for the per-viewer limit: the tenant token if there is one, else the client address
    (the first X-Forwarded-For hop: requests come through Traefik)."""
    token = bearer(request)
    if token:
        return "t:" + hashlib.sha256(token.encode()).hexdigest()[:16]
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return "a:" + (forwarded or (request.client.host if request.client else "?"))


async def _public_gate(request: Request, widget: str | None = None, *, rate: int = RATE, key_rate: int = KEY_RATE,
                       bucket: str = ""):
    """The embed key, its origin and its widgets. Returns (embed, origin)."""
    origin = request.headers.get("origin")
    key = request.query_params.get("key") or request.headers.get("x-embed-key")
    embed = await embeds.get(key)
    if embed is None:
        raise ApiError("bad_key", 401, "unknown or revoked embed key")
    embed = await _with_dashboard_widgets_embed(embed)
    if not origin:
        raise ApiError("origin_required", 403, "requests need an Origin header (made by a browser page)")
    if normalize_origin(origin) not in embed.origins:
        raise ApiError("forbidden_origin", 403, f"embed key {embed.name!r} isn't allowed on {origin}")
    if widget is not None and not embed.allows_widget(widget):
        if widget not in (await _revision(None)).widgets:      # a typo isn't a permission problem
            raise ApiError("unknown_widget", 404, f"there is no widget {widget!r}")
        raise ApiError("widget_not_allowed", 403, f"embed key {embed.name!r} may not show {widget!r} "
                       "(task ctl -- add-embed <name> --widget <widget> adds it)")
    wait = ratelimit.wait(f"{embed.key}{bucket}:{_viewer(request)}", rate)
    if wait:
        raise ApiError("rate_limited", 429, f"more than {rate} requests a minute from this viewer "
                       f"(embed key {embed.name!r})", retry_after=round(wait))
    wait = ratelimit.wait(embed.key + bucket, key_rate)
    if wait:
        raise ApiError("rate_limited", 429, f"more than {key_rate} requests a minute from all viewers of embed key "
                       f"{embed.name!r}", retry_after=round(wait))
    return embed, origin


async def _with_dashboard_widgets_embed(embed):
    """An embed that lists dashboards may also show their widgets (a dashboard is shown whole)."""
    if not embed.dashboards or "*" in embed.widgets:
        return embed
    found = await dashboards.refresh()
    extra = set()
    for d in found.values():
        if d.get("published") and d.get("layout") and embed.allows_dashboard(d["name"], d["audience"]):
            extra |= D.widgets_used(d["layout"])
    return dataclasses.replace(embed, widgets=tuple(sorted(set(embed.widgets) | extra))) if extra else embed


async def _with_dashboard_widgets(embed, scope):
    """A tenant assigned a dashboard may use its widgets (the same data it sees in the dashboard), on top of
    its own widget grants. The scope's fingerprint names the dashboards (and versions) that did so, so cached
    renders follow a change of rules."""
    granted = scope.values("widget")
    if not granted or "*" in granted:          # no widget grants: any tenant-safe widget already
        return scope
    mine = [d for d in (await dashboards.refresh()).values() if d.get("layout") and _may_open(d, embed, scope)]
    extra = set().union(*(D.widgets_used(d["layout"]) for d in mine)) - set(granted) if mine else set()
    if not extra:
        return scope
    tag = hashlib.sha256(",".join(sorted(f"{d['name']}:{d['published']['version']}" for d in mine)).encode()).hexdigest()[:8]
    return dataclasses.replace(scope, grants={**scope.grants, "widget": tuple(sorted(set(granted) | extra))},
                               version=f"{scope.version}+d{tag}")


async def _load_scope(tenant: str):
    from playground_helpers.widgets import load_scope

    try:
        return await asyncio.to_thread(load_scope, tenant)
    except Exception as e:
        log.warning("entitlements for %s: %s", tenant, e)
        raise ApiError("entitlements_unavailable", 503, "the tenant's entitlements can't be read right now") from None


async def _tenant(request: Request, embed):
    """For a tenant embed: the Scope of the caller's token (401 without a valid one). None for other embeds."""
    if not embed.tenant:
        return None
    token = bearer(request)
    if not token:
        raise ApiError("token_required", 401, f"embed {embed.name!r} shows tenant data: send the page's tenant "
                                              "token (Authorization: Bearer ...)")
    try:
        claims = await tenancy.verify(token, embed.name)
    except TokenError as e:
        raise ApiError(e.code, 401, e.message) from None
    if not embed.allows_tenant(claims["t"]):
        raise ApiError("bad_token", 401, "the tenant token's tenant isn't one this embed serves")
    scope = await _load_scope(claims["t"])
    if scope is None:
        raise ApiError("tenant_inactive", 401, "this tenant has no active entitlements")
    return await _with_dashboard_widgets(embed, scope)


async def _backend(request: Request):
    """An app backend calling server-to-server: its embed key and the embed's server secret."""
    key = request.headers.get("x-embed-key") or request.query_params.get("key")
    embed = await embeds.get(key)
    secret = bearer(request)
    if embed is None or not embed.tenant or not secret or not await tenancy.check_secret(embed.name, secret):
        raise ApiError("bad_secret", 401, "unknown tenant embed key, or the wrong server secret")
    return embed


def _gallery_user(request: Request) -> str:
    user = request.headers.get("x-auth-request-preferred-username") or request.headers.get("x-auth-request-user")
    if not user:
        raise ApiError("unauthenticated", 401, f"sign in through widgets.{DOMAIN}")
    return user


async def _revision(ref: str | None):
    try:
        return await registry.revision(ref)
    except LookupError as e:
        raise ApiError("not_found", 404, str(e)) from None


async def _render(rev, name: str, params: dict, *, nocache: bool = False, scope=None) -> tuple[dict, bool]:
    meta = rev.widgets.get(name)
    if meta is None:
        raise ApiError("unknown_widget", 404, f"no widget {name!r} at {rev.ref}")
    # A tenant's render is cached for that tenant (and that version of its entitlements) only.
    key = (rev.sha, name, tuple(sorted(params.items())), scope.fingerprint if scope else None)
    timeout = float(meta.get("timeout", 20))

    async def compute():
        try:
            res = await pool.call("render", {"root": rev.root, "prefix": rev.prefix, "name": name, "params": params,
                                             "scope": scope.to_json() if scope else None}, timeout + 2)
        except Timeout:
            res = {"error": {"code": "timeout", "status": 504,
                             "message": f"{name} took longer than its {int(timeout)} s timeout"}}
        except Busy:
            raise ApiError("busy", 503, "the widget server is busy; try again shortly") from None
        except Crashed:
            res = {"error": {"code": "widget_error", "status": 500, "message": f"{name} crashed its worker"}}
        if "error" in res:
            return res, ERROR_TTL
        return res, float(meta.get("cache", 300))

    if nocache:
        renders.items.pop(key, None)
    res, cached = await renders.get_or_compute(key, compute)
    if "error" in res:
        err = res["error"]
        error_id = secrets.token_hex(4)
        log.warning("render %s %s at %s failed [%s]: %s\n%s", name, params, rev.ref, error_id, err.get("message"),
                    err.get("traceback", ""))
        raise ApiError(err.get("code", "widget_error"), int(err.get("status", 500)), err.get("message", "error"),
                       error_id=error_id, traceback=err.get("traceback"), source=err.get("source"))
    layout = dict(res["ok"])
    layout.update({"revision": rev.sha[:12], "ref": rev.ref, "cached": cached})
    return layout, cached


def _given(request: Request) -> dict:
    """The widget parameters a lookup's options depend on: ?p.category=groceries (at most 10, short)."""
    return dict(sorted((k[2:], v[:200]) for k, v in request.query_params.items() if k.startswith("p.") and k[2:])[:10])


async def _lookup(rev, name: str, param: str, q: str, limit: int, scope=None, given: dict | None = None) -> list:
    if name not in rev.widgets:
        raise ApiError("unknown_widget", 404, f"no widget {name!r} at {rev.ref}")
    given = given or {}
    key = (rev.sha, name, param, q, limit, scope.fingerprint if scope else None, tuple(sorted(given.items())))

    async def compute():
        try:
            res = await pool.call("lookup", {"root": rev.root, "prefix": rev.prefix, "name": name, "param": param,
                                             "q": q, "limit": limit, "scope": scope.to_json() if scope else None,
                                             "given": given},
                                  LOOKUP_TIMEOUT)
        except Timeout:
            res = {"error": {"code": "timeout", "status": 504, "message": "the lookup took too long"}}
        except Busy:
            raise ApiError("busy", 503, "the widget server is busy; try again shortly") from None
        except Crashed:
            res = {"error": {"code": "widget_error", "status": 500, "message": "the lookup crashed its worker"}}
        return res, (ERROR_TTL if "error" in res else 300.0)

    res, _ = await lookups.get_or_compute(key, compute)
    if "error" in res:
        err = res["error"]
        raise ApiError(err.get("code", "widget_error"), int(err.get("status", 500)), err.get("message", "error"),
                       traceback=err.get("traceback"), source=err.get("source"))
    return res["ok"]


def _json(data, status=200, origin=None, max_age: int | None = None, private: bool = False) -> Response:
    resp = JSONResponse(data, status_code=status)
    if max_age is not None:
        resp.headers["Cache-Control"] = f"{'private' if private else 'public'}, max-age={max_age}"
    resp = _cors(resp, origin)
    if private:       # a tenant's answer: never reuse it for another token
        resp.headers["Vary"] = "Origin, Authorization"
    return resp


def _api(gallery: bool):
    """Wrap an endpoint: errors become {code, message, error_id} JSON."""

    def deco(fn):
        async def endpoint(request: Request):
            origin = request.headers.get("origin") if not gallery else None
            try:
                if gallery:
                    _gallery_user(request)
                return await fn(request)
            except ApiError as e:
                return _json(_error_body(e, gallery), e.status, origin)

        return endpoint

    return deco


# --- public API -------------------------------------------------------------------------

def _visible(rev, embed, scope=None) -> list[dict]:
    return [w for n, w in rev.widgets.items() if (embed is None or embed.allows_widget(n)) and
            (not (embed and embed.tenant) or (w.get("tenant") and scope is not None and scope.allows_widget(n)))]


@_api(gallery=False)
async def api_list(request: Request):
    embed, origin = await _public_gate(request)
    scope = await _tenant(request, embed)
    rev = await _revision(None)
    return _json({"api": VERSION, "revision": rev.sha[:12], "widgets": _visible(rev, embed, scope),
                  "categories": rev.taxonomy.get("categories", {}), "kinds": rev.taxonomy.get("kinds", {})}, origin=origin,
                 max_age=30, private=scope is not None)


@_api(gallery=False)
async def api_widget(request: Request):
    name = request.path_params["name"]
    embed, origin = await _public_gate(request, name)
    scope = await _tenant(request, embed)
    rev = await _revision(None)
    if name not in {w["name"] for w in _visible(rev, embed, scope)}:
        raise ApiError("unknown_widget", 404, f"no widget {name!r}")
    return _json(rev.widgets[name], origin=origin, max_age=30, private=scope is not None)


@_api(gallery=False)
async def api_render(request: Request):
    name = request.path_params["name"]
    embed, origin = await _public_gate(request, name)
    scope = await _tenant(request, embed)
    rev = await _revision(None)
    layout, cached = await _render(rev, name, _params(request), scope=scope)
    layout.pop("traceback", None)
    return _json(layout, origin=origin, max_age=min(60, int(layout.get("ttl") or 0)), private=scope is not None)


@_api(gallery=False)
async def api_lookup(request: Request):
    name = request.path_params["name"]
    embed, origin = await _public_gate(request, name)
    scope = await _tenant(request, embed)
    rev = await _revision(None)
    q = request.query_params.get("q", "")
    limit = int(request.query_params.get("limit", "20") or 20)
    return _json(await _lookup(rev, name, request.path_params["param"], q, limit, scope=scope,
                               given=_given(request)), origin=origin,
                 max_age=60, private=scope is not None)


@_api(gallery=False)
async def api_me(request: Request):
    """A tenant page's own entitlements (what its token's tenant may see), so the page can tell its user."""
    from playground_helpers.widgets._scope import entitlements

    embed, origin = await _public_gate(request)
    scope = await _tenant(request, embed)
    if scope is None:
        raise ApiError("not_found", 404, "only tenant embeds have a tenant")
    rev = await _revision(None)
    out = entitlements(scope)
    out["widgets_on_this_embed"] = [w["name"] for w in _visible(rev, embed, scope)]
    out["dashboards"] = [n for n, d in (await dashboards.refresh()).items() if _may_open(d, embed, scope)]
    return _json(out, origin=origin, max_age=0, private=True)


@_api(gallery=False)
async def api_tenant_token(request: Request):
    """App backends: a 10-minute token for one of their tenants (the signed-in user's)."""
    embed = await _backend(request)
    try:
        body = await request.json()
    except ValueError:
        body = {}
    tenant = str((body or {}).get("tenant") or "")
    if not tenant or not embed.allows_tenant(tenant) or await _load_scope(tenant) is None:
        raise ApiError("tenant_inactive", 403, "no active tenant by that id for this embed")
    try:
        token, exp = await tenancy.mint(embed.name, tenant)
    except TokenError as e:
        raise ApiError(e.code, 503, e.message) from None
    resp = _json({"token": token, "expires_at": exp, "tenant": tenant})
    resp.headers["Cache-Control"] = "no-store"
    return resp


@_api(gallery=False)
async def api_tenants(request: Request):
    """App backends: the active tenants this embed may get tokens for."""
    from playground_helpers.widgets import list_tenants

    embed = await _backend(request)
    try:
        rows = await asyncio.to_thread(list_tenants)
    except Exception as e:
        log.warning("listing tenants: %s", e)
        raise ApiError("entitlements_unavailable", 503, "the entitlements can't be read right now") from None
    resp = _json([r for r in rows if embed.allows_tenant(r["tenant"])])
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _may_open(dash: dict, embed, scope) -> bool:
    """A published dashboard the embed lists (a tenant embed: tenant dashboards only) and, for a tenant,
    one of whose assignment rules matches it."""
    if dash.get("published") is None or not embed.allows_dashboard(dash["name"], dash["audience"]):
        return False
    return scope is None or D.tenant_may_open(dash, scope)


@_api(gallery=False)
async def api_dashboards(request: Request):
    embed, origin = await _public_gate(request)
    scope = await _tenant(request, embed)
    found = [D.summary(d) for d in (await dashboards.refresh()).values() if _may_open(d, embed, scope)]
    return _json({"api": VERSION, "dashboards": found}, origin=origin, max_age=30, private=scope is not None)


@_api(gallery=False)
async def api_dashboard(request: Request):
    name = request.path_params["name"]
    embed, origin = await _public_gate(request)
    scope = await _tenant(request, embed)
    dash = (await dashboards.refresh()).get(name)
    if dash is None or not _may_open(dash, embed, scope):
        raise ApiError("unknown_dashboard", 404, f"no dashboard {name!r}")
    rev = await _revision(None)
    usable = {w["name"] for w in _visible(rev, embed, scope)}
    out = {**D.summary(dash), "layout": dash["layout"],
           "filters": await _filters(dash["layout"], rev, scope),
           # Widgets this viewer can't use here (gone from main, or not theirs): the page leaves a gap for them.
           "unavailable": sorted(D.widgets_used(dash["layout"]) - usable),
           "needs": D.needs(dash["layout"], rev.widgets)}
    return _json(out, origin=origin, max_age=30, private=scope is not None)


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


async def api_preflight(request: Request):
    origin = request.headers.get("origin")
    resp = Response(status_code=204)
    if origin:
        resp.headers.update({"Access-Control-Allow-Origin": origin, "Vary": "Origin",
                             "Access-Control-Allow-Methods": "GET, OPTIONS",
                             "Access-Control-Allow-Headers": "X-Embed-Key, Authorization",
                             "Access-Control-Max-Age": "600"})
    return resp


# --- gallery API (signed in) -----------------------------------------------------------------

@_api(gallery=True)
async def g_list(request: Request):
    rev = await _revision(request.query_params.get("_ref"))
    out = rev.public()
    out["examples"] = rev.examples
    out["available"] = await registry.available()
    return _json(out)


@_api(gallery=True)
async def g_widget(request: Request):
    rev = await _revision(request.query_params.get("_ref"))
    name = request.path_params["name"]
    if name not in rev.widgets:
        raise ApiError("unknown_widget", 404, f"no widget {name!r} at {rev.ref}")
    return _json({**rev.widgets[name], "example": rev.examples.get(name, {}), "revision": rev.sha[:12],
                  "ref": rev.ref})


async def _preview_scope(request: Request):
    """Staff previewing a widget as a tenant (?_tenant=<id>): that tenant's current scope. In the dashboard
    builder's preview (?_dash=<name>) also that dashboard's widgets, as if it were assigned to the tenant."""
    tenant = request.query_params.get("_tenant")
    if not tenant:
        return None
    scope = await _load_scope(tenant)
    if scope is None:
        raise ApiError("tenant_inactive", 404, f"no current tenant {tenant!r} (inactive, ended, or not synced)")
    dash = request.query_params.get("_dash")
    granted = scope.values("widget")
    if dash and granted and "*" not in granted:
        ver = await asyncio.to_thread(D.load_version, dash)
        extra = D.widgets_used(ver["layout"]) - set(granted) if ver else set()
        if extra:
            scope = dataclasses.replace(scope, grants={**scope.grants, "widget": tuple(sorted(set(granted) | extra))},
                                        version=f"{scope.version}+preview:{dash}:{ver['version']}")
    return scope


@_api(gallery=True)
async def g_render(request: Request):
    rev = await _revision(request.query_params.get("_ref"))
    scope = await _preview_scope(request)
    layout, _ = await _render(rev, request.path_params["name"], _params(request),
                              nocache=request.query_params.get("_nocache") == "1", scope=scope)
    if scope is not None:     # a tenant preview's map tiles come from g_tiles (the page has no key or token)
        layout = tilegate.for_preview(layout, PUBLIC_URL, request.query_params["_tenant"], request.query_params.get("_ref"),
                                      request.query_params.get("_dash"))
    else:                     # dataset and private-server tiles too (a branch preview's own datasets)
        layout = tilegate.for_gallery(layout, PUBLIC_URL, request.query_params.get("_ref"))
    return _json(layout)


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


@_api(gallery=True)
async def g_lookup(request: Request):
    rev = await _revision(request.query_params.get("_ref"))
    q = request.query_params.get("q", "")
    limit = int(request.query_params.get("limit", "20") or 20)
    return _json(await _lookup(rev, request.path_params["name"], request.path_params["param"], q, limit,
                               scope=await _preview_scope(request), given=_given(request)))


@_api(gallery=True)
async def g_tenants(request: Request):
    """Every tenant, from every provider, with its state: the admin page's list."""
    from playground_helpers.widgets import list_tenants

    try:
        rows = await asyncio.to_thread(list_tenants, everyone=True)
    except Exception as e:
        raise ApiError("entitlements_unavailable", 503, f"the entitlements can't be read: {e}") from None
    return _json({"tenants": rows})


@_api(gallery=True)
async def g_tenant(request: Request):
    """One tenant's entitlements (whatever its state) and the tenant-safe widgets it may use."""
    from playground_helpers.widgets._scope import entitlements

    from playground_helpers.widgets import load_scope

    tenant = request.path_params["tenant"]
    scope = await asyncio.to_thread(load_scope, tenant, current_only=False)
    if scope is None:
        raise ApiError("not_found", 404, f"no tenant {tenant!r}")
    rev = await _revision(request.query_params.get("_ref"))
    out = entitlements(scope)
    out["widgets_usable"] = [n for n, w in rev.widgets.items() if w.get("tenant") and scope.allows_widget(n)]
    out["widgets_internal"] = [n for n, w in rev.widgets.items() if not w.get("tenant")]
    out["examples"] = {n: rev.examples.get(n, {}) for n in out["widgets_usable"]}
    # Its dashboards, and the rules that give them (staff see these whatever the tenant's state).
    out["dashboards"] = [
        {"name": n, "title": d["title"], "version": (d.get("published") or {}).get("version"),
         "rules": [D.describe(a["rule"]) for a in d["assignments"] if D.matches(a["rule"], scope)]}
        for n, d in (await dashboards.refresh(force=True)).items()
        if d["audience"] == "tenant" and any(D.matches(a["rule"], scope) for a in d["assignments"])]
    return _json(out)


def _with_problems(dash: dict, rev) -> dict:
    out = {k: v for k, v in dash.items() if k != "layout"}
    out["assignments"] = [{**a, "describe": D.describe(a["rule"])} for a in dash["assignments"]]
    out["problems"] = D.problems(dash["layout"], rev.widgets) if dash.get("layout") else []
    return out


@_api(gallery=True)
async def g_dashboards(request: Request):
    """Every dashboard (staff): published and latest versions, assignments, problems against main (or ?_ref)."""
    rev = await _revision(request.query_params.get("_ref"))
    found = await dashboards.refresh(force=True)
    return _json({"ref": rev.ref, "dashboards": [_with_problems(d, rev) for d in found.values()]})


@_api(gallery=True)
async def g_dashboard(request: Request):
    """One dashboard (staff): ?version=N (default the latest, draft or published), with its problems."""
    name = request.path_params["name"]
    rev = await _revision(request.query_params.get("_ref"))
    dash = (await dashboards.refresh(force=True)).get(name)
    if dash is None:
        raise ApiError("not_found", 404, f"no dashboard {name!r}")
    v = request.query_params.get("version")
    if v is not None and not v.isdigit():
        raise ApiError("param_invalid", 400, "version is a number")
    ver = await asyncio.to_thread(D.load_version, name, int(v) if v else None)
    if ver is None:
        raise ApiError("not_found", 404, f"dashboard {name!r} has no version {v}")
    out = _with_problems(dash, rev)
    # The current tenants its rules match (the builder previews as the first of them).
    out["matched"] = [] if dash["audience"] != "tenant" or not dash["assignments"] else [
        s.tenant for s in await _tenant_scopes() if any(D.matches(a["rule"], s) for a in dash["assignments"])]
    out.update(version=ver, layout=ver["layout"], problems=D.problems(ver["layout"], rev.widgets),
               filters=await _filters(ver["layout"], rev, await _preview_scope(request)))
    return _json(out)


@_api(gallery=True)
async def g_dashboard_check(request: Request):
    """A layout's problems against main (or ?_ref), before it is saved: [{level, where, message}]."""
    try:
        layout = await request.json()
    except ValueError:
        raise ApiError("param_invalid", 400, "send the dashboard as JSON") from None
    rev = await _revision(request.query_params.get("_ref"))
    p = D.problems(layout, rev.widgets)
    return _json({"ref": rev.ref, "revision": rev.sha[:12], "problems": p, "ok": not D.has_errors(p)})


# Who may build and publish: these Keycloak groups (oauth2-proxy passes them as X-Auth-Request-Groups).
EDITOR_GROUPS = {"dashboard-editors", "playground-admins"}


def _groups(request: Request) -> set[str]:
    raw = request.headers.get("x-auth-request-groups") or ""
    return {g.strip().lstrip("/") for g in raw.split(",") if g.strip()}


def _editor(request: Request) -> str:
    user = _gallery_user(request)
    if not _groups(request) & EDITOR_GROUPS:
        raise ApiError("not_an_editor", 403, "building dashboards is for dashboard editors (playgroundctl "
                                             "dashboard-editor USER, or the Keycloak group dashboard-editors)")
    return user


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        raise ApiError("param_invalid", 400, "send JSON") from None
    if not isinstance(body, dict):
        raise ApiError("param_invalid", 400, "send a JSON object")
    return body


async def _write(fn, *args):
    try:
        out = await asyncio.to_thread(fn, *args)
    except D.WriteError as e:
        raise ApiError(e.code, e.status, e.message) from None
    await dashboards.refresh(force=True)
    return out


@_api(gallery=True)
async def g_whoami(request: Request):
    return _json({"user": _gallery_user(request), "editor": bool(_groups(request) & EDITOR_GROUPS)})


@_api(gallery=True)
async def g_dashboard_create(request: Request):
    """New dashboard {name, title, audience} (a blank one), or {name, from: NAME} (a copy of its latest version)."""
    user = _editor(request)
    b = await _body(request)
    if b.get("from"):
        # A copy of what is published (the latest draft only if it was never published).
        pub = ((await dashboards.refresh(force=True)).get(b["from"]) or {}).get("published")
        src = await asyncio.to_thread(D.load_version, b["from"], pub["version"] if pub else None)
        if src is None:
            raise ApiError("not_found", 404, f"no dashboard {b['from']!r}")
        layout = {**src["layout"], "title": b.get("title") or f"{src['layout'].get('title', b['from'])} (copy)"}
    else:
        if b.get("audience") not in D.AUDIENCES:
            raise ApiError("param_invalid", 400, "audience is 'tenant' or 'internal'")
        layout = D.blank(str(b.get("title") or b.get("name") or "").strip(), b["audience"])
    version = await _write(D.create, str(b.get("name") or ""), layout, user)
    return _json({"name": b["name"], "version": version}, status=201)


@_api(gallery=True)
async def g_dashboard_draft(request: Request):
    """Save the draft: {layout, base} (base: the version the editor started from). Answers the draft's version
    and its problems (a draft may have errors; publishing may not)."""
    user = _editor(request)
    name = request.path_params["name"]
    b = await _body(request)
    if not isinstance(b.get("layout"), dict) or not isinstance(b.get("base"), int):
        raise ApiError("param_invalid", 400, "send {layout, base}")
    version = await _write(D.save_draft, name, b["layout"], b["base"], user)
    rev = await _revision(request.query_params.get("_ref"))
    return _json({"version": version, "problems": D.problems(b["layout"], rev.widgets)})


@_api(gallery=True)
async def g_dashboard_publish(request: Request):
    """Publish the latest draft {version, note}: refused (422, with the problems) if it has errors against main."""
    user = _editor(request)
    name = request.path_params["name"]
    b = await _body(request)
    ver = await asyncio.to_thread(D.load_version, name, b.get("version"))
    if ver is None:
        raise ApiError("not_found", 404, f"{name} has no version {b.get('version')}")
    rev = await _revision(None)
    p = D.problems(ver["layout"], rev.widgets)
    if D.has_errors(p):
        return _json({"code": "has_errors", "message": "fix the errors before publishing", "problems": p}, 422)
    await _write(D.publish, name, ver["version"], str(b.get("note") or ""), user)
    return _json({"version": ver["version"], "problems": p})


@_api(gallery=True)
async def g_dashboard_rollback(request: Request):
    user = _editor(request)
    b = await _body(request)
    return _json({"version": await _write(D.rollback, request.path_params["name"], int(b.get("version") or 0), user)})


@_api(gallery=True)
async def g_dashboard_discard(request: Request):
    """Set the draft aside {base}: kept as 'discarded' (History restores it); answers the published version."""
    user = _editor(request)
    b = await _body(request)
    if not isinstance(b.get("base"), int):
        raise ApiError("param_invalid", 400, "send {base}: the draft's version")
    return _json({"published": await _write(D.discard, request.path_params["name"], b["base"], user)})


@_api(gallery=True)
async def g_dashboard_restore(request: Request):
    """Make an earlier version the draft again {version, base}; a current draft is set aside first."""
    user = _editor(request)
    b = await _body(request)
    if not isinstance(b.get("version"), int) or not isinstance(b.get("base"), int):
        raise ApiError("param_invalid", 400, "send {version, base}")
    return _json({"version": await _write(D.restore, request.path_params["name"], b["version"], b["base"], user)})


@_api(gallery=True)
async def g_dashboard_archive(request: Request):
    user = _editor(request)
    return _json({"archived": await _write(D.archive, request.path_params["name"], user)})


@_api(gallery=True)
async def g_dashboard_history(request: Request):
    return _json({"versions": await asyncio.to_thread(D.history, request.path_params["name"])})


async def _filters(layout: dict, rev, scope) -> list[dict]:
    """A dashboard's filters with what each offers (D.filter_values). Staff (no tenant) see a dimension-only
    filter offer every value granted to anyone: read only when such a filter needs it."""
    out = D.filter_values(layout, rev.widgets, scope)
    if scope is None and any(f.get("dimension") and not f["values"] and "lookup" not in f for f in out):
        out = D.filter_values(layout, rev.widgets, None, await _granted_dimensions())
    return out


async def _granted_dimensions() -> dict[str, list]:
    """Every grant dimension in use (not widget, dataset, column) and the values granted in it."""
    dims: dict[str, set] = {}
    for s in await _tenant_scopes():
        for d, vals in s.grants.items():
            if d not in ("widget", "dataset", "column"):
                dims.setdefault(d, set()).update(v for v in vals if v != "*")
    return {d: sorted(v) for d, v in sorted(dims.items())}


async def _tenant_scopes() -> list:
    from playground_helpers.widgets import list_tenants

    rows = await asyncio.to_thread(list_tenants)
    scopes = await asyncio.gather(*(_load_scope(r["tenant"]) for r in rows))
    return [s for s in scopes if s is not None]


@_api(gallery=True)
async def g_dashboard_rule_check(request: Request):
    """Which current tenants a rule matches now (before it is saved): {rule} -> {ok, problem, tenants}."""
    b = await _body(request)
    problem = D.check_rule(b.get("rule"))
    tenants = [] if problem else [{"tenant": s.tenant, "name": s.name} for s in await _tenant_scopes()
                                  if D.matches(b["rule"], s)]
    return _json({"ok": problem is None, "problem": problem, "tenants": tenants})


@_api(gallery=True)
async def g_dashboard_assign(request: Request):
    user = _editor(request)
    name = request.path_params["name"]
    dash = (await dashboards.refresh(force=True)).get(name)
    if dash is None:
        raise ApiError("not_found", 404, f"no dashboard {name!r}")
    if dash["audience"] != "tenant":
        raise ApiError("param_invalid", 400, "an internal dashboard takes no rules (internal embeds that list it "
                                             "show it)")
    b = await _body(request)
    problem = D.check_rule(b.get("rule"))
    if problem:
        raise ApiError("param_invalid", 400, problem)
    return _json({"id": await _write(D.assign, name, b["rule"], str(b.get("note") or ""), user)}, status=201)


@_api(gallery=True)
async def g_dashboard_unassign(request: Request):
    user = _editor(request)
    rid = request.path_params["rule"]
    return _json({"removed": await _write(D.unassign, request.path_params["name"], int(rid), user)})


@_api(gallery=True)
async def g_dashboard_preview(request: Request):
    """A layout as <pg-dashboard> needs it (the builder's preview): its filters (kept to ?_tenant's grants) and
    the widgets it can't show (gone, or internal ones on a tenant dashboard)."""
    layout = await _body(request)
    rev = await _revision(request.query_params.get("_ref"))
    scope = await _preview_scope(request)
    used = D.widgets_used(layout)
    usable = {n for n in used if n in rev.widgets and (layout.get("audience") != "tenant" or rev.widgets[n].get("tenant"))}
    return _json({"name": "", **D.summary({"name": "", "title": layout.get("title", ""), "audience":
                                           layout.get("audience", "tenant"), "description": layout.get("description", ""),
                                           "layout": layout}),
                  "layout": layout, "filters": await _filters(layout, rev, scope),
                  "unavailable": sorted(used - usable), "problems": D.problems(layout, rev.widgets),
                  "needs": D.needs(layout, rev.widgets)})


@_api(gallery=True)
async def g_dimensions(request: Request):
    """The grant dimensions in use and their values (for filters and rules), and the tenant providers."""
    from playground_helpers.widgets import list_tenants

    providers = sorted({r["provider"] for r in await asyncio.to_thread(list_tenants)})
    return _json({"dimensions": await _granted_dimensions(), "providers": providers})


@_api(gallery=True)
async def g_refs(request: Request):
    return _json(await registry.refs())


@_api(gallery=True)
async def g_embeds(request: Request):
    return _json([e.public() for e in await embeds.all()])


@_api(gallery=True)
async def g_problems(request: Request):
    rev = await _revision(request.query_params.get("_ref"))
    return _json({"ref": rev.ref, "revision": rev.sha[:12], "problems": rev.problems})


# --- pages ---------------------------------------------------------------------------------------

_assets = {"at": 0.0, "v": ""}


def _asset_version() -> str:
    """A stamp of the static files (their newest change), added to the pages' asset URLs (?v=): a changed file
    gets a new URL, so a browser never keeps an old stylesheet beside a new script. Rechecked every 2 seconds."""
    import time as _t

    now = _t.time()
    if now - _assets["at"] > 2:
        newest = max((f.stat().st_mtime for f in STATIC.rglob("*") if f.is_file()), default=0.0)
        _assets.update(at=now, v=hashlib.sha256(str(newest).encode()).hexdigest()[:10])
    return _assets["v"]


def _page(template: str, request: Request, **ctx) -> HTMLResponse:
    user = request.headers.get("x-auth-request-preferred-username") or request.headers.get("x-auth-request-user")
    if not user:
        return HTMLResponse(f"Sign in at https://widgets.{DOMAIN}", status_code=401)
    html = templates.get_template(template).render(user=user, public_url=PUBLIC_URL, gitea=GITEA_PUBLIC, v=_asset_version(),
                                               ref=request.query_params.get("_ref") or "main", **ctx)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


async def page_index(request: Request):
    return _page("index.html", request, page="index")


async def page_widget(request: Request):
    return _page("widget.html", request, page="widget", name=request.path_params["name"])


async def page_tenants(request: Request):
    return _page("tenants.html", request, page="tenants")


async def page_dashboards(request: Request):
    return _page("dashboards.html", request, page="dashboards")


async def page_dashboard(request: Request):
    return _page("dashboard.html", request, page="dashboard", name=request.path_params["name"])


async def page_docs(request: Request):
    return _page("docs.html", request, page="docs")


async def embed_js(request: Request):
    resp = FileResponse(STATIC / "js" / "embed.js", media_type="text/javascript")   # built from web/src/embed.ts
    resp.headers.update({"Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=60"})
    return resp


async def healthz(request: Request):
    return JSONResponse({"ok": True, "main": registry.main.sha[:12] if registry.main else None,
                         "widgets": len(registry.main.widgets) if registry.main else 0})


class PublicStatic(StaticFiles):
    """Static files any page may load (module scripts are fetched with CORS)."""

    def __init__(self, *a, max_age: int = 300, **kw):
        super().__init__(*a, **kw)
        self.max_age = max_age

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers.setdefault("Cache-Control", f"public, max-age={self.max_age}")
        if path.endswith((".mjs", ".js")):
            resp.headers["Content-Type"] = "text/javascript; charset=utf-8"
        return resp


def _helpers_dir() -> str:
    import importlib.util
    spec = importlib.util.find_spec("playground_helpers")
    return str(Path(spec.origin).parent) if spec and spec.origin else ""


HELPERS = Path(os.environ.get("WIDGETS_HELPERS_DIR") or _helpers_dir())


def _helpers_stamp() -> float:
    try:
        return max((f.stat().st_mtime for f in HELPERS.rglob("*.py")), default=0.0)
    except OSError:
        return 0.0


async def watch_helpers():
    """Workers import playground_helpers once. When the helpers change (an edit
    synced into the pod), replace the workers and forget results made with the old code."""
    stamp = await asyncio.to_thread(_helpers_stamp)
    while True:
        await asyncio.sleep(5)
        now = await asyncio.to_thread(_helpers_stamp)
        if now != stamp:
            stamp = now
            log.info("playground_helpers changed: recycling the workers")
            await pool.recycle()
            renders.clear()
            lookups.clear()
            registry.main = None      # re-described with the new code on the next poll


@contextlib.asynccontextmanager
async def lifespan(app):
    await pool.start()
    tasks = [asyncio.create_task(registry.watch_main()), asyncio.create_task(watch_helpers())]
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
        await pool.stop()


routes = [
    Route("/healthz", healthz),
    Route("/embed.js", embed_js),
    Mount("/static/vendor", app=PublicStatic(directory=VENDOR, check_dir=False, max_age=86400), name="vendor"),
    Mount("/static", app=PublicStatic(directory=STATIC, max_age=60), name="static"),
    Route("/api/v1/widgets", api_list),
    Route("/api/v1/widgets/{name}", api_widget),
    Route("/api/v1/widgets/{name}/render", api_render),
    Route("/api/v1/widgets/{name}/lookup/{param}", api_lookup),
    Route("/api/v1/tiles/curated/{source}/feature/{fid:int}", api_tiles),
    Route("/api/v1/tiles/{server}/{source}/{z}/{x}/{y}", api_tiles),
    Route("/api/v1/tenant-token", api_tenant_token, methods=["POST"]),
    Route("/api/v1/me", api_me),
    Route("/api/v1/tenants", api_tenants),
    Route("/api/v1/dashboards", api_dashboards),
    Route("/api/v1/dashboards/{name}", api_dashboard),
    Route("/api/{path:path}", api_preflight, methods=["OPTIONS"]),
    Route("/gallery-api/v1/widgets", g_list),
    Route("/gallery-api/v1/widgets/{name}", g_widget),
    Route("/gallery-api/v1/widgets/{name}/render", g_render),
    Route("/gallery-api/v1/widgets/{name}/lookup/{param}", g_lookup),
    Route("/gallery-api/v1/tiles/curated/{source}/feature/{fid:int}", g_tiles),
    Route("/gallery-api/v1/tiles/{server}/{source}/{z}/{x}/{y}", g_tiles),
    Route("/gallery-api/v1/refs", g_refs),
    Route("/gallery-api/v1/dashboards", g_dashboards),
    Route("/gallery-api/v1/whoami", g_whoami),
    Route("/gallery-api/v1/dimensions", g_dimensions),
    Route("/gallery-api/v1/dashboards", g_dashboard_create, methods=["POST"]),
    Route("/gallery-api/v1/dashboards/check", g_dashboard_check, methods=["POST"]),
    Route("/gallery-api/v1/dashboards/preview", g_dashboard_preview, methods=["POST"]),
    Route("/gallery-api/v1/dashboards/rule-check", g_dashboard_rule_check, methods=["POST"]),
    Route("/gallery-api/v1/dashboards/{name}", g_dashboard),
    Route("/gallery-api/v1/dashboards/{name}/draft", g_dashboard_draft, methods=["PUT"]),
    Route("/gallery-api/v1/dashboards/{name}/publish", g_dashboard_publish, methods=["POST"]),
    Route("/gallery-api/v1/dashboards/{name}/discard", g_dashboard_discard, methods=["POST"]),
    Route("/gallery-api/v1/dashboards/{name}/restore", g_dashboard_restore, methods=["POST"]),
    Route("/gallery-api/v1/dashboards/{name}/rollback", g_dashboard_rollback, methods=["POST"]),
    Route("/gallery-api/v1/dashboards/{name}/archive", g_dashboard_archive, methods=["POST"]),
    Route("/gallery-api/v1/dashboards/{name}/history", g_dashboard_history),
    Route("/gallery-api/v1/dashboards/{name}/rules", g_dashboard_assign, methods=["POST"]),
    Route("/gallery-api/v1/dashboards/{name}/rules/{rule:int}", g_dashboard_unassign, methods=["DELETE"]),
    Route("/gallery-api/v1/embeds", g_embeds),
    Route("/gallery-api/v1/problems", g_problems),
    Route("/gallery-api/v1/tenants", g_tenants),
    Route("/gallery-api/v1/tenants/{tenant}", g_tenant),
    Route("/", page_index),
    Route("/w/{name}", page_widget),
    Route("/docs", page_docs),
    Route("/tenants", page_tenants),
    Route("/dashboards", page_dashboards),
    Route("/d/{name}", page_dashboard),
    Route("/w", lambda r: RedirectResponse("/")),
]

app = Starlette(routes=routes, lifespan=lifespan, middleware=[Middleware(GZipMiddleware, minimum_size=1000)])
