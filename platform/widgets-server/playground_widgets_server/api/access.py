"""Who may see what: an embed key, its origin and its rate limits; a tenant's token and entitlements (with the
widgets of the dashboards assigned to it); app backends; staff previewing as a tenant."""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib

from starlette.requests import Request

from .. import dashboards as D
from .. import ratelimit
from ..embeds import normalize_origin
from ..tenancy import TokenError, bearer
from .core import KEY_RATE, RATE, ApiError, _revision, dashboards, embeds, log, tenancy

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


def _visible(rev, embed, scope=None) -> list[dict]:
    return [w for n, w in rev.widgets.items() if (embed is None or embed.allows_widget(n)) and
            (not (embed and embed.tenant) or (w.get("tenant") and scope is not None and scope.allows_widget(n)))]


def _may_open(dash: dict, embed, scope) -> bool:
    """A published dashboard the embed lists (a tenant embed: tenant dashboards only) and, for a tenant,
    one of whose assignment rules matches it."""
    if dash.get("published") is None or not embed.allows_dashboard(dash["name"], dash["audience"]):
        return False
    return scope is None or D.tenant_may_open(dash, scope)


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


async def _tenant_scopes() -> list:
    from playground_helpers.widgets import list_tenants

    rows = await asyncio.to_thread(list_tenants)
    scopes = await asyncio.gather(*(_load_scope(r["tenant"]) for r in rows))
    return [s for s in scopes if s is not None]


async def _granted_dimensions() -> dict[str, list]:
    """Every grant dimension in use (not widget, dataset, column) and the values granted in it."""
    dims: dict[str, set] = {}
    for s in await _tenant_scopes():
        for d, vals in s.grants.items():
            if d not in ("widget", "dataset", "column"):
                dims.setdefault(d, set()).update(v for v in vals if v != "*")
    return {d: sorted(v) for d, v in sorted(dims.items())}
