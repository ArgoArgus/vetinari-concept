"""The gallery's pages (signed in), embed.js and the static files, and the health check."""

from __future__ import annotations

import hashlib

from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.staticfiles import StaticFiles

from .api.core import DOMAIN, GITEA_PUBLIC, PUBLIC_URL, STATIC, registry, templates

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


async def page_sources(request: Request):
    return _page("sources.html", request, page="sources")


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
