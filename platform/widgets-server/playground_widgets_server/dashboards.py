"""Dashboards: layouts of widgets, stored as data (docs/dashboards-plan.md).

A dashboard is a name, a title, an audience and a layout per device type. Its versions live in the sandbox
database (schema `dashboards`, made by the identity chart's sandbox bootstrap); staff publish them
(playgroundctl dashboard-publish now, the gallery's builder later). The widget server only reads them.

Audience:
- `tenant`: for customers' pages. Only tenant-safe widgets; shown through tenant embeds that list it, to
  the tenants its assignment rules match.
- `internal`: for the team's own tools. Any widget; shown only through internal (unscoped) embeds that list
  it, and in the gallery. Never to a tenant.

The layout (format version 1):

    {"title": "...", "description": "...", "audience": "tenant" | "internal",
     "filters": [{"id": "region", "label": "Region", "dimension": "region"}],
     "layouts": {"desktop": LAYOUT, "tablet": LAYOUT | {"derived_from": "desktop"}, "phone": ...}}

    LAYOUT = {"canvas": [ITEM, ...], "left": DRAWER, "right": DRAWER}           (drawers optional)
    ITEM   = {"id", "widget": NAME | "kind": "filters", "x", "y", "w", "h", "z", "attrs", "params"}
             canvas: x and w in columns of GRID, y in rows of 8px, h rows or "fill" / "auto"
    DRAWER = {"width": px, "mode": "overlay" | "push", "open": bool,
              "states": [{"id", "title", "when": null | {"from": ITEM_ID, "param": NAME | [NAME, ...]},
                          "items": [ITEM, ...]}]}                        (drawer items: no x/y/w)
    params: {PARAM: {"value": "7"} | {"filter": FILTER_ID} | {"from": ITEM_ID | [ITEM_ID, ...], "param": NAME}}
            "*": {"from": ...} takes everything those items emit which the widget accepts. `when.from` may also
            name several items: the state shows on a selection in any of them.

Assignment rules (tenant dashboards): a tenant may open the dashboard when any rule matches; every condition
in a rule must hold: {"tenants": [ID, ...], "provider": NAME, "grants": [{"dimension", "value", "exactly"}]}.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time

log = logging.getLogger("widgets.dashboards")

GRID = 48
DEVICES = ("desktop", "tablet", "phone")
AUDIENCES = ("tenant", "internal")
KINDS = ("widget", "filters")
MODES = ("overlay", "push")
NAME = re.compile(r"^[a-z][a-z0-9-]{1,62}$")
ID = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
TTL = 15.0
# Attributes a placed widget may set (embed.js's host attributes that make sense per item).
ITEM_ATTRS = {"fill", "frameless", "header", "map-controls", "empty", "errors", "theme"}


# --- checking a layout ---------------------------------------------------------------------------

def sources(v) -> list:
    """`from` as a list (one item id, or several)."""
    return v if isinstance(v, list) else [v]


def _problem(problems: list, level: str, where: str, message: str) -> None:
    problems.append({"level": level, "where": where, "message": message})


def _items(layout: dict):
    """Every item of a device layout, with where it is: ("canvas", item) and ("right/<state>", item)."""
    for it in layout.get("canvas") or []:
        yield "canvas", it
    for side in ("left", "right"):
        for st in ((layout.get(side) or {}).get("states") or []):
            for it in st.get("items") or []:
                yield f"{side}/{st.get('id', '?')}", it


def check_shape(d) -> list[dict]:
    """What is wrong with a dashboard's structure, without looking at the widgets."""
    p: list[dict] = []
    if not isinstance(d, dict):
        return [{"level": "error", "where": "", "message": "a dashboard is a JSON object"}]
    if not str(d.get("title") or "").strip():
        _problem(p, "error", "title", "a dashboard needs a title")
    if d.get("audience") not in AUDIENCES:
        _problem(p, "error", "audience", "audience is 'tenant' (customers' pages) or 'internal' (the team's tools)")
    filters = d.get("filters") or []
    fids = set()
    for i, f in enumerate(filters if isinstance(filters, list) else []):
        where = f"filters[{i}]"
        if not isinstance(f, dict) or not ID.match(str(f.get("id", ""))):
            _problem(p, "error", where, "a filter needs an id (lowercase letters, digits, _ or -)")
            continue
        if f["id"] in fids:
            _problem(p, "error", where, f"filter id {f['id']!r} is used twice")
        fids.add(f["id"])
        if not str(f.get("dimension") or "").strip():
            _problem(p, "error", where, "a filter takes its choices from a grant dimension (dimension)")
    layouts = d.get("layouts")
    if not isinstance(layouts, dict) or not isinstance(layouts.get("desktop"), dict):
        _problem(p, "error", "layouts", "a dashboard needs a desktop layout")
        return p
    for dev, lay in layouts.items():
        where = f"layouts.{dev}"
        if dev not in DEVICES:
            _problem(p, "error", where, f"device types are {', '.join(DEVICES)}")
            continue
        if not isinstance(lay, dict):
            _problem(p, "error", where, "a layout is an object")
            continue
        if "derived_from" in lay:
            if dev == "desktop" or lay["derived_from"] not in layouts or lay["derived_from"] == dev:
                _problem(p, "error", where, "derived_from names another device's layout (desktop is never derived)")
            continue
        _check_layout(p, where, lay, fids)
    return p


def _check_layout(p: list, where: str, lay: dict, fids: set) -> None:
    ids: dict[str, dict] = {}
    for spot, it in _items(lay):
        w = f"{where}.{spot}"
        if not isinstance(it, dict) or not ID.match(str(it.get("id", ""))):
            _problem(p, "error", w, "an item needs an id (lowercase letters, digits, _ or -)")
            continue
        if it["id"] in ids:
            _problem(p, "error", w, f"item id {it['id']!r} is used twice in this layout")
        ids[it["id"]] = it
        kind = "widget" if "widget" in it else it.get("kind")
        if kind not in KINDS:
            _problem(p, "error", f"{w}.{it['id']}", "an item is a widget (widget: NAME) or kind 'filters'")
        bad = set(it.get("attrs") or {}) - ITEM_ATTRS
        if bad:
            _problem(p, "error", f"{w}.{it['id']}", f"attributes an item can't set: {', '.join(sorted(bad))}")
        if spot == "canvas":
            _check_box(p, f"{w}.{it['id']}", it)
    for spot, it in _items(lay):
        if not isinstance(it, dict):
            continue
        for param, b in (it.get("params") or {}).items():
            w = f"{where}.{spot}.{it.get('id')}.params.{param}"
            if not isinstance(b, dict) or len({"value", "filter", "from"} & set(b)) != 1:
                _problem(p, "error", w, "a parameter is {value}, {filter} or {from}")
            elif "filter" in b and b["filter"] not in fids:
                _problem(p, "error", w, f"no filter {b['filter']!r}")
            elif "from" in b and (not sources(b["from"]) or any(f not in ids for f in sources(b["from"]))):
                _problem(p, "error", w, f"no item {b['from']!r} in this layout")
            elif param == "*" and "from" not in b:
                _problem(p, "error", w, "'*' takes what another item emits ({from})")
    for side in ("left", "right"):
        dr = lay.get(side)
        if dr is None:
            continue
        w = f"{where}.{side}"
        if not isinstance(dr, dict) or not dr.get("states"):
            _problem(p, "error", w, "a drawer has at least one state")
            continue
        if dr.get("mode", "overlay") not in MODES:
            _problem(p, "error", w, f"a drawer's mode is {' or '.join(MODES)}")
        if not isinstance(dr.get("width", 360), int) or not 160 <= dr.get("width", 360) <= 800:
            _problem(p, "error", w, "a drawer's width is 160 to 800 pixels")
        if sum(1 for st in dr["states"] if st.get("when") is None) != 1:
            _problem(p, "error", w, "a drawer has exactly one default state (when: null)")
        for st in dr["states"]:
            wh = st.get("when")
            if wh is not None and (not isinstance(wh, dict) or not wh.get("param") or not sources(wh.get("from"))
                                   or any(f not in ids for f in sources(wh.get("from")))):
                _problem(p, "error", f"{w}/{st.get('id')}", "when names an item in this layout (from) and a param")


def _check_box(p: list, where: str, it: dict) -> None:
    x, y, w, h = it.get("x"), it.get("y"), it.get("w"), it.get("h")
    if not (isinstance(x, int) and isinstance(w, int) and 0 <= x and 1 <= w and x + w <= GRID):
        _problem(p, "error", where, f"x and w are columns: 0 <= x, 1 <= w, x + w <= {GRID}")
    if not (isinstance(y, int) and y >= 0):
        _problem(p, "error", where, "y is a row, 0 or more")
    if not (h in ("fill", "auto") or (isinstance(h, int) and h >= 1)):
        _problem(p, "error", where, "h is rows (1 or more), 'fill' or 'auto'")


def widgets_used(d: dict) -> set[str]:
    return {it["widget"] for lay in (d.get("layouts") or {}).values() if isinstance(lay, dict)
            for _, it in _items(lay) if isinstance(it, dict) and it.get("widget")}


def check_widgets(d: dict, widgets: dict) -> list[dict]:
    """What is wrong with the dashboard against the widgets (name -> metadata, as the registry has them)."""
    p: list[dict] = []
    tenant = d.get("audience") == "tenant"
    for dev, lay in (d.get("layouts") or {}).items():
        if not isinstance(lay, dict) or "derived_from" in lay:
            continue
        ids = {it["id"]: it for _, it in _items(lay) if isinstance(it, dict) and "id" in it}
        for spot, it in _items(lay):
            if not isinstance(it, dict) or not it.get("widget"):
                continue
            where = f"layouts.{dev}.{spot}.{it.get('id')}"
            meta = widgets.get(it["widget"])
            if meta is None:
                _problem(p, "error", where, f"there is no widget {it['widget']!r} on main")
                continue
            if tenant and not meta.get("tenant"):
                _problem(p, "error", where, f"{it['widget']} isn't tenant-safe: a tenant dashboard can't use it")
            accepts = {q["name"] for q in meta.get("params") or []}
            bound = set(it.get("params") or {})
            for param, b in (it.get("params") or {}).items():
                w = f"{where}.params.{param}"
                if param != "*" and param not in accepts:
                    _problem(p, "error", w, f"{it['widget']} has no parameter {param!r}")
                    continue
                if isinstance(b, dict) and "from" in b:
                    want = {b.get("param") or param} if param != "*" else accepts
                    for f in sources(b["from"]):
                        src = widgets.get((ids.get(f) or {}).get("widget") or "", {})
                        if f in ids and not set(src.get("emits") or []) & want:
                            _problem(p, "error", w, f"{f} doesn't emit {', '.join(sorted(want))}")
            for q in meta.get("params") or []:
                if q.get("required") and q["name"] not in bound and "*" not in bound:
                    _problem(p, "warning", where, f"{it['widget']} needs {q['name']!r}: it shows a prompt until "
                                                  "it gets one")
        for side in ("left", "right"):
            for st in ((lay.get(side) or {}).get("states") or []):
                wh = st.get("when")
                if isinstance(wh, dict):
                    want = wh["param"] if isinstance(wh["param"], list) else [wh["param"]]
                    for f in sources(wh.get("from")):
                        src = widgets.get((ids.get(f) or {}).get("widget") or "", {})
                        if f in ids and not set(want) & set(src.get("emits") or []):
                            _problem(p, "error", f"layouts.{dev}.{side}/{st.get('id')}",
                                     f"{f} doesn't emit {', '.join(want)}")
    return p


def problems(d, widgets: dict) -> list[dict]:
    p = check_shape(d)
    return p if any(x["level"] == "error" and x["where"] in ("", "layouts") for x in p) else p + check_widgets(d, widgets)


def has_errors(p: list[dict]) -> bool:
    return any(x["level"] == "error" for x in p)


def filter_values(d: dict, widgets: dict, scope=None) -> list[dict]:
    """Each filter with the values to offer: the choices of the widget parameters bound to it, kept to what the
    tenant is granted in its dimension (a tenant granted all of it, or no tenant: every choice)."""
    out = []
    for f in d.get("filters") or []:
        choices: list[str] = []
        for lay in (d.get("layouts") or {}).values():
            if not isinstance(lay, dict):
                continue
            for _, it in _items(lay):
                meta = widgets.get((it or {}).get("widget") or "", {})
                for param, b in ((it or {}).get("params") or {}).items():
                    if isinstance(b, dict) and b.get("filter") == f["id"]:
                        q = next((q for q in meta.get("params") or [] if q["name"] == param), {})
                        choices += [str(c) for c in q.get("choices") or [] if str(c) not in choices]
        granted = scope.values(f["dimension"]) if scope is not None else ()
        if granted and "*" not in granted:
            choices = [c for c in choices if c in granted] if choices else list(granted)
        out.append({**f, "values": choices})
    return out


# --- who may open it -----------------------------------------------------------------------------

def check_rule(rule) -> str | None:
    """None if an assignment rule is well formed, else what is wrong."""
    if not isinstance(rule, dict) or not rule or set(rule) - {"tenants", "provider", "grants"}:
        return "a rule has one or more of: tenants, provider, grants"
    if "tenants" in rule and (not isinstance(rule["tenants"], list) or not rule["tenants"]):
        return "tenants is a list of tenant ids"
    if "provider" in rule and not str(rule["provider"] or "").strip():
        return "provider names a tenant provider"
    for g in rule.get("grants") or []:
        if not isinstance(g, dict) or not g.get("dimension") or not g.get("value"):
            return "each grant condition has a dimension and a value"
    if "grants" in rule and not rule["grants"]:
        return "grants is a list of {dimension, value}"
    return None


def matches(rule: dict, scope) -> bool:
    """Whether a tenant (its current Scope) matches an assignment rule: every condition holds."""
    if check_rule(rule):
        return False
    if "tenants" in rule and scope.tenant not in rule["tenants"]:
        return False
    if "provider" in rule and scope.provider != rule["provider"]:
        return False
    for g in rule.get("grants") or []:
        vals = scope.values(g["dimension"])
        if not (g["value"] in vals or (not g.get("exactly") and "*" in vals)):
            return False
    return True


def describe(rule: dict) -> str:
    parts = []
    if rule.get("tenants"):
        parts.append("tenant " + " or ".join(rule["tenants"]))
    if rule.get("provider"):
        parts.append(f"provider {rule['provider']}")
    for g in rule.get("grants") or []:
        parts.append(f"{g['dimension']} has {g['value']}" + (" (exactly)" if g.get("exactly") else ""))
    return " and ".join(parts)


def tenant_may_open(dash: dict, scope) -> bool:
    return dash["audience"] == "tenant" and any(matches(r["rule"], scope) for r in dash["assignments"])


# --- reading them --------------------------------------------------------------------------------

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
                               ORDER BY version DESC LIMIT 1) l ON true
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
    """One version of a dashboard (default: the latest of any status), for staff."""
    with _connect() as con:
        row = con.execute(f"""
            SELECT version, status, layout, note, created_by, created_at::text FROM dashboards.versions
            WHERE dashboard = %s {"AND version = %s" if version is not None else ""}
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


def summary(dash: dict, widgets: dict | None = None) -> dict:
    """A dashboard as a list shows it (no layout)."""
    layout = dash.get("layout") or {}
    out = {"name": dash["name"], "title": dash["title"], "description": dash["description"],
           "audience": dash["audience"], "version": (dash.get("published") or {}).get("version"),
           "devices": sorted(k for k in (layout.get("layouts") or {}) if k in DEVICES)}
    if widgets is not None:
        out["widgets"] = sorted(widgets_used(layout))
    return out
