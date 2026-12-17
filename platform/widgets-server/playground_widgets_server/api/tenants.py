"""Tenants and embed keys: a tenant page's own entitlements, tenant tokens and the tenant list for app backends,
and the gallery's tenant pages, embed keys and grant dimensions."""

from __future__ import annotations

import asyncio

from starlette.requests import Request

from .. import dashboards as D
from ..tenancy import TokenError
from .access import _backend, _granted_dimensions, _load_scope, _may_open, _public_gate, _tenant, _visible
from .core import ApiError, _api, _json, _revision, dashboards, embeds, log, tenancy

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
    # Its own files (tenants/tenant_<id>/), and the granted widgets it can't use for want of some.
    out["files"] = [{"name": n, "size": size, "modified": modified} for n, size, modified in scope.files]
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


@_api(gallery=True)
async def g_embeds(request: Request):
    return _json([e.public() for e in await embeds.all()])


@_api(gallery=True)
async def g_dimensions(request: Request):
    """The grant dimensions in use and their values (for filters and rules), and the tenant providers."""
    from playground_helpers.widgets import list_tenants

    providers = sorted({r["provider"] for r in await asyncio.to_thread(list_tenants)})
    return _json({"dimensions": await _granted_dimensions(), "providers": providers})
