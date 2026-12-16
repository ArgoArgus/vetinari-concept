"""Dashboards: the published ones an embed (and its tenant) may open; for staff every version, its problems,
the builder's preview, and for dashboard editors drafts, publishing, history and the rules for who sees one."""

from __future__ import annotations

import asyncio

from starlette.requests import Request

from .. import dashboards as D
from .access import _granted_dimensions, _may_open, _preview_scope, _public_gate, _tenant, _tenant_scopes, _visible
from .core import VERSION, ApiError, _api, _gallery_user, _json, _revision, dashboards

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
