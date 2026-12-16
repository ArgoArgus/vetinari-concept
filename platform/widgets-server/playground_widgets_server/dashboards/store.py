"""Reading dashboards from the sandbox database (read only): the current set, refreshed every TTL seconds, one
version, a dashboard's history, and a dashboard as a list shows it."""

from __future__ import annotations

import asyncio
import json
import logging
import time

from .layout import DEVICES, widgets_used

log = logging.getLogger("widgets.dashboards")

TTL = 15.0


def _connect():
    import psycopg

    from playground_helpers.credentials import sandbox_url

    return psycopg.connect(sandbox_url(), connect_timeout=10, autocommit=True,
                           options="-c default_transaction_read_only=on -c statement_timeout=10000")


def _load() -> dict[str, dict]:
    """Every dashboard that isn't archived: its latest published version, its latest version of any kind,
    and its current assignments."""
    with _connect() as con:
        rows = con.execute("""
            SELECT d.name, d.title, d.created_by, d.created_at::text,
                   p.version, p.layout, p.note, p.created_by, p.created_at::text,
                   l.version, l.status, l.created_at::text
            FROM dashboards.dashboards d
            LEFT JOIN LATERAL (SELECT * FROM dashboards.versions v WHERE v.dashboard = d.name
                               AND v.status = 'published' ORDER BY version DESC LIMIT 1) p ON true
            LEFT JOIN LATERAL (SELECT * FROM dashboards.versions v WHERE v.dashboard = d.name
                               AND v.status <> 'discarded' ORDER BY version DESC LIMIT 1) l ON true
            WHERE d.archived_at IS NULL ORDER BY d.name""").fetchall()
        assigned: dict[str, list] = {}
        for aid, name, rule, note, by, at in con.execute("""
                SELECT id, dashboard, rule, note, created_by, created_at::text FROM dashboards.assignments
                WHERE removed_at IS NULL ORDER BY id"""):
            assigned.setdefault(name, []).append({"id": aid, "rule": rule, "note": note, "by": by, "at": at})
    out = {}
    for (name, title, by, at, pv, layout, note, pby, pat, lv, lstatus, lat) in rows:
        layout = layout if isinstance(layout, dict) else (json.loads(layout) if layout else None)
        out[name] = {"name": name, "title": (layout or {}).get("title") or title,
                     "audience": (layout or {}).get("audience", "tenant"),
                     "description": (layout or {}).get("description", ""),
                     "created_by": by, "created_at": at,
                     "published": None if pv is None else {"version": pv, "note": note, "by": pby, "at": pat},
                     "latest": None if lv is None else {"version": lv, "status": lstatus, "at": lat},
                     "layout": layout, "assignments": assigned.get(name, [])}
    return out


def load_version(name: str, version: int | None = None) -> dict | None:
    """One version of a dashboard (default: the current one, the latest that isn't a discarded draft), for staff."""
    with _connect() as con:
        row = con.execute(f"""
            SELECT version, status, layout, note, created_by, created_at::text FROM dashboards.versions
            WHERE dashboard = %s {"AND version = %s" if version is not None else "AND status <> 'discarded'"}
            ORDER BY version DESC LIMIT 1""", (name, version) if version is not None else (name,)).fetchone()
    if row is None:
        return None
    layout = row[2] if isinstance(row[2], dict) else json.loads(row[2])
    return {"version": row[0], "status": row[1], "layout": layout, "note": row[3], "by": row[4], "at": row[5]}


class Dashboards:
    """The published dashboards, read from the database every TTL seconds (the last good set if it fails)."""

    def __init__(self):
        self.by_name: dict[str, dict] = {}
        self.loaded = 0.0
        self.lock = asyncio.Lock()

    async def refresh(self, force: bool = False) -> dict[str, dict]:
        async with self.lock:
            if force or time.time() - self.loaded > TTL:
                try:
                    self.by_name = await asyncio.to_thread(_load)
                except Exception as e:
                    log.warning("can't read dashboards: %s", e)
                self.loaded = time.time()
        return self.by_name


def history(name: str) -> list[dict]:
    with _connect() as con:
        return [{"version": v, "status": s, "note": n, "by": b, "at": a} for v, s, n, b, a in con.execute(
            "SELECT version, status, note, created_by, created_at::text FROM dashboards.versions "
            "WHERE dashboard = %s ORDER BY version DESC", (name,))]


def summary(dash: dict, widgets: dict | None = None) -> dict:
    """A dashboard as a list shows it (no layout)."""
    layout = dash.get("layout") or {}
    out = {"name": dash["name"], "title": dash["title"], "description": dash["description"],
           "audience": dash["audience"], "version": (dash.get("published") or {}).get("version"),
           "devices": sorted(k for k in (layout.get("layouts") or {}) if k in DEVICES)}
    if widgets is not None:
        out["widgets"] = sorted(widgets_used(layout))
    return out
