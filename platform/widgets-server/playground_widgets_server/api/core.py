"""What every route shares: configuration, the server's state (the worker pool, the registry of widgets,
embed keys, dashboards, tenant tokens, the caches), API errors and JSON answers."""

from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ..cache import TTLCache
from .. import dashboards as D
from ..embeds import Embeds
from ..pool import Pool
from ..registry import Registry
from ..tenancy import Tenancy

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("widgets")

HERE = Path(__file__).parent.parent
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


def _given(request: Request) -> dict:
    """The widget parameters a lookup's options depend on: ?p.category=groceries (at most 10, short)."""
    return dict(sorted((k[2:], v[:200]) for k, v in request.query_params.items() if k.startswith("p.") and k[2:])[:10])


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


async def api_preflight(request: Request):
    origin = request.headers.get("origin")
    resp = Response(status_code=204)
    if origin:
        resp.headers.update({"Access-Control-Allow-Origin": origin, "Vary": "Origin",
                             "Access-Control-Allow-Methods": "GET, OPTIONS",
                             "Access-Control-Allow-Headers": "X-Embed-Key, Authorization",
                             "Access-Control-Max-Age": "600"})
    return resp
