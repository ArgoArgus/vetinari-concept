"""A small MCP client over streamable HTTP (what Claude Code speaks to the
playground's endpoints), enough to prove them: initialize, list tools, call
a tool."""

from __future__ import annotations

import itertools
import json

from . import web

PROTOCOL = "2025-06-18"


class MCPError(RuntimeError):
    pass


class MCP:
    def __init__(self, url: str, token: str) -> None:
        self.url = url
        self.s = web.session()
        self.s.headers.update({"Authorization": f"token {token}",
                               "Accept": "application/json, text/event-stream"})
        self.ids = itertools.count(1)
        self.session_id: str | None = None
        self.server_info: dict = {}

    def _post(self, body: dict, timeout: int = 180):
        headers = {"Mcp-Session-Id": self.session_id} if self.session_id else {}
        if self.session_id:
            headers["MCP-Protocol-Version"] = PROTOCOL
        return self.s.post(self.url, json=body, headers=headers, timeout=timeout)

    @staticmethod
    def _parse(r) -> dict | None:
        if r.status_code == 202 or not r.text.strip():
            return None
        if "text/event-stream" in r.headers.get("content-type", ""):
            msg = None
            for line in r.text.splitlines():
                if line.startswith("data:"):
                    data = json.loads(line[5:])
                    if "id" in data:
                        msg = data
            return msg
        return r.json()

    def request(self, method: str, params: dict | None = None, timeout: int = 180) -> dict:
        r = self._post({"jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": params or {}}, timeout)
        if r.status_code >= 400:
            raise MCPError(f"{method}: HTTP {r.status_code} {r.text.strip()[:200]}")
        self.session_id = r.headers.get("Mcp-Session-Id", self.session_id)
        msg = self._parse(r)
        if not msg:
            raise MCPError(f"{method}: no answer")
        if "error" in msg:
            raise MCPError(f"{method}: {msg['error'].get('message')}")
        return msg["result"]

    def initialize(self) -> dict:
        res = self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                          "clientInfo": {"name": "playground-check", "version": "1"}})
        self.server_info = res.get("serverInfo", {})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return res

    def tools(self) -> list[str]:
        return sorted(t["name"] for t in self.request("tools/list").get("tools", []))

    def call(self, tool: str, timeout: int = 300, **arguments) -> str:
        """Call a tool; its text content (joined), or MCPError if it failed."""
        res = self.request("tools/call", {"name": tool, "arguments": arguments}, timeout)
        text = "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        if res.get("isError"):
            raise MCPError(f"{tool}: {text[:400]}")
        if not text and res.get("structuredContent") is not None:
            text = json.dumps(res["structuredContent"])
        return text
