"""A PNG of a rendered widget, drawn by the headless Chromium in the notebook image.

    r = run("~/projects/widgets/outlet_profile.py")
    r.png()                 # the last line of a cell: the picture; through MCP, an image the agent can look at

The picture is drawn from the render's own JSON (no second call to the widget
server) by embed.js, as a host page would draw it. Pods have no internet:
requests outside the platform go through the egress proxy, as the helpers'
do, so registered tile servers (a map's layers) are drawn and anything else
(Mapbox's basemap) is left out, which the caption says.

Chromium runs in a subprocess: notebook kernels already run an event loop,
which Playwright's sync API refuses to share.
"""

from __future__ import annotations

import base64
import json
import os
import re
import socket
import subprocess
import sys
from dataclasses import dataclass

from .. import _config
from .._bao import PlaygroundError

HOST = f"widgets.{_config.domain()}"
PAGE = f"https://{HOST}/__playground_shot__"


@dataclass
class Shot:
    """A PNG of a widget. Shows as the picture in JupyterLab and marimo, and as an image through MCP."""

    data: bytes
    width: int
    height: int
    caption: str
    errors: list = None           # what went wrong while drawing (map layers, tiles, scripts); empty: nothing

    @property
    def ok(self) -> bool:
        return not self.errors

    def _repr_png_(self) -> bytes:
        return self.data

    def _repr_mimebundle_(self, include=None, exclude=None):
        return {"image/png": base64.b64encode(self.data).decode(), "text/plain": repr(self)}

    def _mime_(self):     # marimo
        return "image/png", self.data

    def save(self, path: str | os.PathLike) -> str:
        with open(os.path.expanduser(path), "wb") as f:
            f.write(self.data)
        return str(path)

    def __repr__(self) -> str:
        return f"<widget picture {self.width}x{self.height}px, {len(self.data) / 1000:.0f} kB: {self.caption}>"


def png(document: str, *, width: int = 720, theme: str = "light", timeout: float = 45, datasets: dict | None = None
        ) -> Shot:
    """Draw `document` (a page with one <pg-widget>) at `width` CSS pixels in the light or dark theme. `datasets`
    ({name: Dataset.describe()}): their tiles are cut here, with this notebook's own read of curated, as the
    widget server would cut them."""
    if theme not in ("light", "dark"):
        raise PlaygroundError("theme must be 'light' or 'dark'")
    try:
        traefik = socket.gethostbyname(HOST)
    except OSError as e:
        raise PlaygroundError(f"can't resolve {HOST} from here ({e}); pictures are drawn in the notebook pods") from None
    job = json.dumps({"document": document, "width": int(width), "theme": theme, "traefik": traefik, "domain": _config.domain(),
                      "datasets": datasets or {}})
    try:
        p = subprocess.run([sys.executable, "-m", "playground_helpers.widgets._shot"], input=job.encode(),
                           capture_output=True, timeout=timeout, env={**os.environ, "PYTHONWARNINGS": "ignore"})
    except subprocess.TimeoutExpired:
        raise PlaygroundError(f"drawing the widget took longer than {timeout:.0f} s") from None
    if p.returncode != 0:
        err = p.stderr.decode(errors="replace").strip().splitlines()
        raise PlaygroundError("couldn't draw the widget: " + (err[-1] if err else f"exit code {p.returncode}"))
    out = json.loads(p.stdout)
    return Shot(base64.b64decode(out["png"]), out["width"], out["height"], out["caption"], out.get("errors") or [])


KEEP_HEADERS = ("content-type", "content-encoding", "cache-control", "access-control-allow-origin")
DATASET_URL = re.compile(r"/(?:gallery-api|api)/v1/tiles/curated/([a-z][a-z0-9_]*)/(?:(\d+)/(\d+)/(\d+)|feature/(\d+))(?:\?|$)")


def _draw(job: dict) -> dict:
    import requests
    from playwright.sync_api import sync_playwright

    from .._config import egress_proxy

    left_out: set[str] = set()
    pending = {"n": 0}
    proxy = egress_proxy()
    outside = requests.Session()
    outside.proxies = {"http": proxy, "https": proxy} if proxy else {}

    errors: list[str] = []
    datasets = job.get("datasets") or {}

    def dataset_route(r, m) -> None:
        """A dataset's tile or one point, cut here exactly as the widget server cuts it."""
        from urllib.parse import parse_qs, urlsplit

        from ._datasets import Dataset, tiler

        name = m.group(1)
        if name not in datasets:
            return r.fulfill(status=404, content_type="application/json", body=json.dumps({"code": "not_found"}))
        t = tiler(Dataset.from_json(datasets[name]))
        query = parse_qs(urlsplit(r.request.url).query)
        if m.group(5):
            row = t.feature(int(m.group(5)))
            return r.fulfill(status=200 if row else 404, content_type="application/json", body=json.dumps(row or {}))
        filters = {k: v for k, v in query.items() if k not in ("f", "c", "w", "key", "_ref", "_tenant")}
        fields = [f for f in (query.get("f") or [""])[0].split(",") if f]
        body = t.tile(int(m.group(2)), int(m.group(3)), int(m.group(4)), filters, fields, (query.get("c") or [None])[0])
        return r.fulfill(status=200, content_type="application/vnd.mapbox-vector-tile", body=body)

    def route(r):
        url = r.request.url
        if url == PAGE:
            return r.fulfill(status=200, content_type="text/html", body=job["document"])
        m = DATASET_URL.search(url)
        if m:
            try:
                return dataset_route(r, m)
            except Exception as e:  # noqa: BLE001  (reported with the picture)
                errors.append(f"dataset tiles: {type(e).__name__}: {e}")       # once per problem, not per tile
                return r.fulfill(status=500, body=b"")
        host = url.split("/")[2].split(":")[0] if "://" in url else ""
        if not url.startswith(("http://", "https://")) or host.endswith("." + _config.domain()):
            return r.continue_()
        # Outside the platform: through the egress proxy, which passes only the registered hosts and refuses the
        # rest at once (Chromium on its own would wait for a connection that never comes).
        if proxy and host not in left_out:
            try:
                got = outside.get(url, headers={"Accept": r.request.headers.get("accept", "*/*")}, timeout=10)
                if got.status_code < 400:
                    headers = {k: v for k, v in got.headers.items() if k.lower() in KEEP_HEADERS and
                               k.lower() != "content-encoding"}
                    headers.setdefault("access-control-allow-origin", "*")
                    return r.fulfill(status=got.status_code, headers=headers, body=got.content)
            except requests.RequestException:
                pass
        left_out.add(host)
        return r.abort()

    with sync_playwright() as p:
        browser = p.chromium.launch(args=[f"--host-resolver-rules=MAP *.{job['domain']} {job['traefik']}",
                                          "--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
        try:
            page = browser.new_page(viewport={"width": job["width"] + 16, "height": 600}, device_scale_factor=2,
                                    color_scheme=job["theme"], ignore_https_errors=True)
            page.on("request", lambda _: pending.__setitem__("n", pending["n"] + 1))
            for ev in ("requestfinished", "requestfailed"):
                page.on(ev, lambda _: pending.__setitem__("n", pending["n"] - 1))

            def host_of(u: str) -> str:
                return u.split("/")[2].split(":")[0] if "://" in u else ""

            # What went wrong: failed data and tile requests (not the outside hosts left out on purpose), the
            # widget's own error events (map layers that can't load), and script and MapLibre errors.
            page.on("response", lambda resp: resp.status >= 400 and host_of(resp.url) not in left_out and errors.append(
                f"HTTP {resp.status} for {resp.url.split('?')[0][-90:]}"))
            page.on("requestfailed", lambda req: host_of(req.url) not in left_out and errors.append(
                f"request failed: {req.url.split('?')[0][-90:]} ({req.failure})"))
            page.on("pageerror", lambda e: errors.append(f"script error: {str(e)[:200]}"))
            page.on("console", lambda msg: msg.type in ("error", "warning") and "Failed to load resource" not in msg.text
                    and (msg.type == "error" or "pg-widget" in msg.text) and errors.append(f"console {msg.type}: {msg.text[:200]}"))
            page.add_init_script("document.addEventListener('pg-widget:error', (e) => { (window.__pgErrors ||= [])"
                                 ".push((e.detail.code || 'error') + ': ' + (e.detail.message || '')); });")
            page.route("**/*", route)
            page.goto(PAGE, wait_until="domcontentloaded")
            page.wait_for_function("() => ['ready', 'empty', 'error'].includes("
                                   "document.querySelector('pg-widget')?.dataset.state)", timeout=30000)
            quiet = 0
            for _ in range(60):            # then let maps and images finish: quiet for 0.6 s, at most ~9 s
                page.wait_for_timeout(150)
                quiet = quiet + 1 if pending["n"] <= 0 else 0
                if quiet >= 4:
                    break
            page.wait_for_timeout(300)     # a map's last frame
            el = page.locator("pg-widget")
            box = el.bounding_box() or {"width": job["width"], "height": 0}
            data = el.screenshot(type="png")
            state = page.evaluate("document.querySelector('pg-widget').dataset.state")
            errors += page.evaluate("window.__pgErrors || []")
        finally:
            browser.close()
    errors = list(dict.fromkeys(errors))
    caption = f"{job['theme']} theme, {state}" + (f", with {len(errors)} problem(s): " + "; ".join(errors[:3]) if errors else "")
    if left_out:
        caption += f"; left out (not reachable from the notebook): {', '.join(sorted(left_out))}"
    return {"png": base64.b64encode(data).decode(), "width": round(box["width"]), "height": round(box["height"]),
            "caption": caption, "errors": errors}


if __name__ == "__main__":
    sys.stdout.write(json.dumps(_draw(json.loads(sys.stdin.buffer.read()))))
