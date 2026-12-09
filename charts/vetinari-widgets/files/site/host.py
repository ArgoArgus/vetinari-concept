"""The embed demo's stand-in for a web app's backend (../frontend, M360): it
holds the tenant embed's server secret and hands its page short-lived tenant
tokens, so the secret never reaches a browser.

    GET /widget-token?tenant=<id>   {token, expires_at, tenant}
    GET /demo-tenants               every current tenant this embed serves (to offer a "sign in as");
                                    the ones flagged demo first

A real backend takes the tenant from the signed-in user's session (for M360:
the subscription OrgMiddleware already resolved), never from the request; the
?tenant= here stands in for that sign-in, which is the one thing a demo page
can't do. Standard library only; runs beside nginx in the embed-demo pod.
"""

import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

API = os.environ.get("WIDGETS_API", "http://widgets.vetinari.svc/api/v1").rstrip("/")
SECRETS = os.environ.get("EMBED_SECRET_DIR", "/etc/embed")


def _read(name: str) -> str:
    with open(os.path.join(SECRETS, name)) as f:
        return f.read().strip()


def call(method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"X-Embed-Key": _read("embed-key"), "Content-Type": "application/json",
                                          "Authorization": f"Bearer {_read('embed-secret')}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except OSError as e:
        return 502, json.dumps({"code": "unreachable", "message": str(e)}).encode()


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
        if url.path == "/widget-token":
            tenant = (parse_qs(url.query).get("tenant") or [""])[0]
            if not tenant:
                return self._send(400, b'{"code": "no_tenant", "message": "sign in as a tenant first"}')
            return self._send(*call("POST", "/tenant-token", {"tenant": tenant}))
        if url.path == "/demo-tenants":
            status, body = call("GET", "/tenants")
            if status == 200:   # demo picks first, then the rest by name
                rows = json.loads(body)
                rows.sort(key=lambda t: (not t.get("demo"), t.get("name") or ""))
                body = json.dumps(rows).encode()
            return self._send(status, body)
        return self._send(404, b'{"code": "not_found"}')

    def log_message(self, fmt, *args):   # one short line per request, no tokens
        print(f"{self.command} {urlsplit(self.path).path} -> {args[1] if len(args) > 1 else ''}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8081), Handler).serve_forever()
