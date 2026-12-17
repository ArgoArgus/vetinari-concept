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

This module puts the server together (its routes, and what runs beside it); the routes are in api/ by what they
serve: widgets.py, tiles.py, dashboards.py, tenants.py, over access.py (who may see what) and core.py (the
server's state, errors, JSON answers). pages.py has the gallery's pages and the static files.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import RedirectResponse
from starlette.routing import Mount, Route

from .api.core import STATIC, VENDOR, api_preflight, log, lookups, pool, registry, renders
from .api.dashboards import (api_dashboard, api_dashboards, g_dashboard, g_dashboard_archive, g_dashboard_assign,
                             g_dashboard_check, g_dashboard_create, g_dashboard_discard, g_dashboard_draft,
                             g_dashboard_history, g_dashboard_preview, g_dashboard_publish, g_dashboard_restore,
                             g_dashboard_rollback, g_dashboard_rule_check, g_dashboard_unassign, g_dashboards, g_whoami)
from .api.tenants import (api_me, api_tenant_token, api_tenants, g_dimensions, g_embeds, g_tenant, g_tenant_reach,
                          g_tenants)
from .api.tiles import api_tiles, g_tiles
from .api.widgets import (api_list, api_lookup, api_render, api_widget, g_list, g_lookup, g_problems, g_refs, g_render,
                          g_sources, g_widget)
from .pages import (PublicStatic, embed_js, healthz, page_dashboard, page_dashboards, page_docs, page_index, page_sources, page_tenants,
                    page_widget)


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
    Route("/gallery-api/v1/tenant-reach", g_tenant_reach),
    Route("/gallery-api/v1/sources", g_sources),
    Route("/gallery-api/v1/tenants/{tenant}", g_tenant),
    Route("/", page_index),
    Route("/w/{name}", page_widget),
    Route("/docs", page_docs),
    Route("/tenants", page_tenants),
    Route("/sources", page_sources),
    Route("/dashboards", page_dashboards),
    Route("/d/{name}", page_dashboard),
    Route("/w", lambda r: RedirectResponse("/")),
]


app = Starlette(routes=routes, lifespan=lifespan, middleware=[Middleware(GZipMiddleware, minimum_size=1000)])
