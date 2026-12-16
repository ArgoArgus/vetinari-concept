"""Embed keys: one per consuming web app, bound to its origins, widgets and dashboards.

Written by `playgroundctl add-embed` to OpenBao KV
(kv/playground/widgets/embeds/<name>) and read here every 15 seconds, so a
removed key stops working within 15 seconds.

A key is a public identifier, like a Mapbox public token: it is in the page.
What it buys is the Origin check, which browsers enforce; see DEMO.md
"Differences from production" for what that does and doesn't protect.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

log = logging.getLogger("widgets.embeds")
TTL = 15.0
FOLDER = "playground/widgets/embeds"


@dataclass(frozen=True)
class Embed:
    name: str
    key: str
    origins: tuple[str, ...]
    widgets: tuple[str, ...]          # ("*",) for every widget
    description: str = ""
    tenant: bool = False              # every call needs a tenant token, and is scoped to its tenant
    tenants: tuple[str, ...] = ("*",)  # the tenants this app may get tokens for
    dashboards: tuple[str, ...] = ()   # the dashboards it may show ("*": every one of its audience)

    def allows_widget(self, name: str) -> bool:
        return "*" in self.widgets or name in self.widgets

    def allows_dashboard(self, name: str, audience: str) -> bool:
        """A tenant embed shows only tenant dashboards; an internal (unscoped) one, either."""
        if self.tenant and audience != "tenant":
            return False
        return "*" in self.dashboards or name in self.dashboards

    def allows_tenant(self, tenant: str) -> bool:
        return "*" in self.tenants or tenant in self.tenants or (
            any(t.endswith(":*") and tenant.startswith(t[:-1]) for t in self.tenants))

    def public(self) -> dict:
        return {"name": self.name, "key": self.key, "origins": list(self.origins),
                "widgets": list(self.widgets), "description": self.description, "tenant": self.tenant,
                "tenants": list(self.tenants), "dashboards": list(self.dashboards)}


def normalize_origin(origin: str) -> str:
    return origin.strip().rstrip("/").lower()


class Embeds:
    def __init__(self):
        self.by_key: dict[str, Embed] = {}
        self.loaded = 0.0
        self.lock = asyncio.Lock()

    def _load(self) -> dict[str, Embed]:
        from playground_helpers import _bao

        out = {}
        for name in _bao.list_keys(f"kv/metadata/{FOLDER}"):
            name = name.rstrip("/")
            try:
                d = _bao.read(f"kv/data/{FOLDER}/{name}")["data"]["data"]
            except Exception as e:
                log.warning("embed %s: %s", name, e)
                continue
            if not d.get("key"):
                continue
            out[d["key"]] = Embed(name, d["key"], tuple(normalize_origin(o) for o in d.get("origins", [])),
                                  tuple(d.get("widgets") or ["*"]), d.get("description", ""),
                                  bool(d.get("tenant")), tuple(d.get("tenants") or ["*"]),
                                  tuple(d.get("dashboards") or ()))
        return out

    async def refresh(self, force: bool = False):
        async with self.lock:
            if not force and time.time() - self.loaded < TTL:
                return
            try:
                self.by_key = await asyncio.to_thread(self._load)
            except Exception as e:   # keep the last good set if OpenBao hiccups
                log.warning("can't read embed keys: %s", e)
            self.loaded = time.time()

    async def get(self, key: str | None) -> Embed | None:
        await self.refresh()
        return self.by_key.get(key or "")

    async def by_name(self, name: str) -> Embed | None:
        await self.refresh()
        return next((e for e in self.by_key.values() if e.name == name), None)

    async def all(self) -> list[Embed]:
        await self.refresh()
        return sorted(self.by_key.values(), key=lambda e: e.name)
