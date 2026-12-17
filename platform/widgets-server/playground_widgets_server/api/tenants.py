"""Tenants and embed keys: a tenant page's own entitlements, tenant tokens and the tenant list for app backends,
and the gallery's tenant pages, embed keys and grant dimensions."""

from __future__ import annotations

import asyncio
import os
import time
from urllib.parse import quote

from starlette.requests import Request

from .. import dashboards as D
from ..tenancy import TokenError
from .access import _backend, _granted_dimensions, _load_scope, _may_open, _public_gate, _tenant, _visible
from .core import DOMAIN, ApiError, _api, _json, _revision, dashboards, embeds, log, tenancy

FILES_PUBLIC = os.environ.get("FILES_PUBLIC_URL", f"https://files.{DOMAIN}").rstrip("/")
RECENT_FILES = 5           # a tenant may have hundreds: the page shows these, the count, and a link to the rest
REACH_TENANTS = 200        # widget reach is worked out over at most this many current tenants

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
    out["widgets_usable"] = [n for n, w in rev.widgets.items() if scope.usable(n, w)]
    out["files"] = files_summary(scope, rev)
    # The granted widgets it can't use for want of files.
    out["widgets_missing_files"] = {
        n: sorted(set(w["tenant_files"]) - {f[0] for f in scope.files}) for n, w in rev.widgets.items()
        if w.get("tenant") and scope.allows_widget(n) and not scope.has_files(w.get("tenant_files"))}
    out["widgets_internal"] = [n for n, w in rev.widgets.items() if not w.get("tenant")]
    out["examples"] = {n: rev.examples.get(n, {}) for n in out["widgets_usable"]}
    # Its dashboards, and the rules that give them (staff see these whatever the tenant's state).
    out["dashboards"] = [
        {"name": n, "title": d["title"], "version": (d.get("published") or {}).get("version"),
         "rules": [D.describe(a["rule"]) for a in d["assignments"] if D.matches(a["rule"], scope)]}
        for n, d in (await dashboards.refresh(force=True)).items()
        if d["audience"] == "tenant" and any(D.matches(a["rule"], scope) for a in d["assignments"])]
    return _json(out)


def files_summary(scope, rev) -> dict:
    """A tenant's own files, summed up (it may have hundreds): how many, their size, the latest few, the files
    its granted widgets need (there or not), and its folder on the files page for the whole list."""
    files = scope.files
    have = {f[0] for f in files}
    needed: dict[str, list[str]] = {}
    for n, w in rev.widgets.items():
        if w.get("tenant") and scope.allows_widget(n):
            for f in w.get("tenant_files") or ():
                needed.setdefault(f, []).append(n)
    folder = f"tenants/{scope.data_schema}/" if scope.data_schema else None
    return {
        "count": len(files), "size": sum(f[1] for f in files), "latest": max((f[2] for f in files), default=None),
        "recent": [{"name": n, "size": size, "modified": m}
                   for n, size, m in sorted(files, key=lambda f: f[2], reverse=True)[:RECENT_FILES]],
        "needed": [{"name": f, "present": f in have, "widgets": sorted(ws)} for f, ws in sorted(needed.items())],
        "folder": folder,
        "url": f"{FILES_PUBLIC}/web/client/files?path={quote('/' + folder.rstrip('/'), safe='')}" if folder else None,
    }


def widget_reach(widgets: dict, scopes: list) -> dict:
    """Per tenant-safe widget (name -> its description): the tenants that may use it, those not granted it, and
    those granted it but missing files it needs (tenant -> the missing names)."""
    out = {}
    for n, w in widgets.items():
        if not w.get("tenant"):
            continue
        out[n] = {"usable": [s.tenant for s in scopes if s.usable(n, w)],
                  "not_granted": [s.tenant for s in scopes if not s.allows_widget(n)],
                  "missing_files": {s.tenant: sorted(set(w.get("tenant_files") or ()) - {f[0] for f in s.files})
                                    for s in scopes if s.allows_widget(n) and not s.has_files(w.get("tenant_files"))}}
    return out


_reach: dict[str, tuple[float, dict]] = {}


@_api(gallery=True)
async def g_tenant_reach(request: Request):
    """Which current tenants may use each tenant-safe widget, and why the others can't (not granted, or missing
    the files it needs): the gallery's "only for ..." tags. Cached for a minute, like the tenants' scopes."""
    from playground_helpers.widgets import list_tenants

    ref = request.query_params.get("_ref")
    hit = _reach.get(ref or "main")
    if hit and hit[0] > time.time():
        return _json(hit[1])
    rev = await _revision(ref)
    try:
        rows = await asyncio.to_thread(list_tenants)
    except Exception as e:
        raise ApiError("entitlements_unavailable", 503, f"the entitlements can't be read: {e}") from None
    if len(rows) > REACH_TENANTS:
        return _json({"tenants": len(rows), "widgets": None,
                      "note": f"more than {REACH_TENANTS} current tenants: see each tenant's page"})
    gate = asyncio.Semaphore(8)

    async def load(t):
        async with gate:
            try:
                return await _load_scope(t)
            except ApiError:
                return None
    scopes = [s for s in await asyncio.gather(*(load(r["tenant"]) for r in rows)) if s is not None]
    names = {r["tenant"]: r["name"] for r in rows}
    out = {"tenants": [{"tenant": s.tenant, "name": names.get(s.tenant, s.tenant)} for s in scopes],
           "widgets": widget_reach(rev.widgets, scopes)}
    _reach[ref or "main"] = (time.time() + 60, out)
    return _json(out)


@_api(gallery=True)
async def g_embeds(request: Request):
    return _json([e.public() for e in await embeds.all()])


@_api(gallery=True)
async def g_dimensions(request: Request):
    """The grant dimensions in use and their values (for filters and rules), and the tenant providers."""
    from playground_helpers.widgets import list_tenants

    providers = sorted({r["provider"] for r in await asyncio.to_thread(list_tenants)})
    return _json({"dimensions": await _granted_dimensions(), "providers": providers})
