"""Widgets: the list, one widget, its render and its lookups, for embeds (public: a key) and the gallery (signed
in, any branch). Renders and lookups run in the worker pool and are cached."""

from __future__ import annotations

import secrets

from starlette.requests import Request

from .. import tilegate
from ..pool import Busy, Crashed, Timeout
from .access import _preview_scope, _public_gate, _tenant, _visible
from .core import (ERROR_TTL, LOOKUP_TIMEOUT, PUBLIC_URL, VERSION, ApiError, _api, _given, _json, _params, _revision,
                   log, lookups, pool, registry, renders)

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


@_api(gallery=True)
async def g_list(request: Request):
    rev = await _revision(request.query_params.get("_ref"))
    out = rev.public()
    out["examples"] = rev.examples
    out["available"] = await registry.available()
    return _json(out)


KINDS = ("sources", "stores", "tiles")


@_api(gallery=True)
async def g_sources(request: Request):
    """What is connected (sources, stores, tile servers: kind, where, description; no secrets), each with the
    widgets that read it, and what widgets read that isn't connected: the gallery's Sources page."""
    rev = await _revision(request.query_params.get("_ref"))
    return _json(sources_page(rev.widgets, await registry.available()))


def sources_page(widgets: dict, avail: dict) -> dict:
    """The Sources page from the widgets' descriptions and what is connected (registry.available())."""
    conns = avail.get("connections") or {k: [{"name": n, "kind": "", "where": "", "description": ""}
                                             for n in avail.get(k, [])] for k in KINDS}
    users: dict[tuple[str, str], list[str]] = {}
    for name, w in sorted(widgets.items()):
        u = w.get("uses") or {}
        for kind in KINDS:
            for n in [*u.get(kind, []), *(u.get("optional", []) if kind == "sources" else [])]:
                users.setdefault((kind, n), []).append(name)
        for n in w.get("requires") or ():         # named by the widget itself: whichever kind it is
            kind = next((k for k in KINDS if n in avail.get(k, [])), "sources")
            if name not in users.get((kind, n), []):
                users.setdefault((kind, n), []).append(name)
    out = {k: [{**c, "widgets": users.pop((k, c["name"]), [])} for c in conns.get(k, [])] for k in KINDS}
    # Named by widgets but not connected (optional ones too: their widgets do without them).
    out["missing"] = [{"kind": k, "name": n, "widgets": ws} for (k, n), ws in sorted(users.items())]
    return out


@_api(gallery=True)
async def g_widget(request: Request):
    rev = await _revision(request.query_params.get("_ref"))
    name = request.path_params["name"]
    if name not in rev.widgets:
        raise ApiError("unknown_widget", 404, f"no widget {name!r} at {rev.ref}")
    return _json({**rev.widgets[name], "example": rev.examples.get(name, {}), "revision": rev.sha[:12],
                  "ref": rev.ref})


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
async def g_lookup(request: Request):
    rev = await _revision(request.query_params.get("_ref"))
    q = request.query_params.get("q", "")
    limit = int(request.query_params.get("limit", "20") or 20)
    return _json(await _lookup(rev, request.path_params["name"], request.path_params["param"], q, limit,
                               scope=await _preview_scope(request), given=_given(request)))


@_api(gallery=True)
async def g_refs(request: Request):
    return _json(await registry.refs())


@_api(gallery=True)
async def g_problems(request: Request):
    rev = await _revision(request.query_params.get("_ref"))
    return _json({"ref": rev.ref, "revision": rev.sha[:12], "problems": rev.problems})
