"""The demo M360 page's backend (DEMO-ONLY): what M360's own backend does for its pages, in miniature.

It holds the tenant embed's server secret (Secret demo-tenants-embed: embed-key, embed-secret, written by
playgroundctl demo-publish) and gives its page short-lived tenant tokens, so the secret never reaches a browser.

    GET /api/token?tenant=<id>     {token, expires_at, tenant}   (embed.js's data-token-url)
    GET /api/tenants               the demo tenants this embed serves: [{tenant_id, name}]
    GET /api/widgets?tenant=<id>   the widgets that tenant may use: ["demo-location-map", ...]
    GET /api/me?tenant=<id>        what that tenant is granted, e.g. {"region": ["north"], "location_type": "all"}

M360 takes the tenant from its signed-in user's session; here a picker on the page stands in for that sign-in,
so only the demo's own tenants (demo:*) are served. Standard library only; beside nginx in the demo-site pod.
"""

import json
import os
import ssl
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

API = os.environ["WIDGETS_API"].rstrip("/")          # https://widgets.<domain>/api/v1 (through Traefik)
ORIGIN = os.environ["SITE_ORIGIN"]                     # this page's origin, which the embed is registered for
SECRETS = os.environ.get("EMBED_SECRET_DIR", "/etc/embed")
TLS = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)


def _read(name: str) -> str:
    with open(os.path.join(SECRETS, name)) as f:
        return f.read().strip()


def call(method: str, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, bytes]:
    auth = f"Bearer {token}" if token else f"Bearer {_read('embed-secret')}"
    sep = "&" if "?" in path else "?"
    req = urllib.request.Request(f"{API}{path}{sep}key={_read('embed-key')}", method=method,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"X-Embed-Key": _read("embed-key"), "Authorization": auth,
                                          "Content-Type": "application/json", "Origin": ORIGIN})
    try:
        with urllib.request.urlopen(req, timeout=15, context=TLS) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (OSError, FileNotFoundError) as e:
        return 502, json.dumps({"code": "unreachable", "message": str(e)}).encode()


def demo_tenant(query: str) -> str | None:
    t = (parse_qs(query).get("tenant") or [""])[0]
    return t if t.startswith("demo:") else None


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/healthz":
            return self._send(200, b'{"ok": true}')
        if url.path == "/api/tenants":
            status, body = call("GET", "/tenants")
            if status == 200:
                rows = [{"tenant_id": t["tenant"], "name": t.get("name") or t["tenant"]}
                        for t in json.loads(body) if str(t.get("tenant", "")).startswith("demo:")]
                body = json.dumps(sorted(rows, key=lambda t: t["name"])).encode()
            return self._send(status, body)
        tenant = demo_tenant(url.query)
        if url.path in ("/api/token", "/api/widgets", "/api/me") and not tenant:
            return self._send(400, b'{"code": "no_tenant", "message": "pick one of the demo tenants"}')
        if url.path == "/api/token":
            return self._send(*call("POST", "/tenant-token", {"tenant": tenant}))
        if url.path == "/api/widgets":
            status, body = call("POST", "/tenant-token", {"tenant": tenant})
            if status != 200:
                return self._send(status, body)
            status, body = call("GET", "/widgets", token=json.loads(body)["token"])
            if status == 200:
                body = json.dumps(sorted(w["name"] for w in json.loads(body)["widgets"])).encode()
            return self._send(status, body)
        if url.path == "/api/me":
            status, body = call("POST", "/tenant-token", {"tenant": tenant})
            if status != 200:
                return self._send(status, body)
            status, body = call("GET", "/me", token=json.loads(body)["token"])
            if status == 200:
                body = json.dumps(json.loads(body).get("grants", {})).encode()
            return self._send(status, body)
        return self._send(404, b'{"code": "not_found"}')

    def log_message(self, fmt, *args):   # one short line per request, never a token
        print(f"{self.command} {urlsplit(self.path).path} -> {args[1] if len(args) > 1 else ''}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8081), Handler).serve_forever()
