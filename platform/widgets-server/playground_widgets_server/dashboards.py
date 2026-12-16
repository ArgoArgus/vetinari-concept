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
     "filters": [FILTER, ...],
     "layouts": {"desktop": LAYOUT, "tablet": LAYOUT | {"derived_from": "desktop"}, "phone": ...}}

    FILTER = {"id": "region", "label": "Region", "dimension": "region" (optional),
              "options": {"widget": NAME, "param": NAME} (optional),
              "follow": {"from": ITEM_ID | [ITEM_ID, ...], "param": NAME} (optional)}
             A dropdown. Its options (filter_values): the `options` widget parameter's choices or server-side
             lookup if given; else the choices of the parameters bound to it, else the lookup of one of them;
             else the values granted in `dimension`. A dimension also keeps the options to a tenant's grants.
             A lookup that takes other parameters of its widget (lookup(q, limit, category=None)) makes the
             dropdown depend on the filters bound to them (`depends`): a Subcategory follows its Category.
             `follow`: a selection in those items that carries `param` sets the filter (a click on a chart
             narrows the whole page; All clears it).
    LAYOUT = {"canvas": [ITEM, ...], "top": {"items": [ITEM, ...]}, "left": DRAWER, "right": DRAWER}
             (the top bar and the drawers are optional; the top bar is fixed above the canvas and holds filters)
    ITEM   = {"id", "widget": NAME | "kind": "filters", "x", "y", "w", "h", "z", "attrs", "params"}
             canvas: x and w in columns of GRID, y in rows of 8px, h rows or "fill" / "auto"
             a filters item may list which filters it shows ("filters": [FILTER_ID, ...]; default all)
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
    """Every item of a device layout, with where it is: ("canvas", item), ("top", item), ("right/<state>", item)."""
    for it in layout.get("canvas") or []:
        yield "canvas", it
    for it in ((layout.get("top") or {}).get("items") or []) if isinstance(layout.get("top"), dict) else []:
        yield "top", it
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
        o = f.get("options")
        if o is not None and (not isinstance(o, dict) or not o.get("widget") or not o.get("param")):
            _problem(p, "error", where, "options names a widget and one of its parameters ({widget, param})")
        fo = f.get("follow")
        if fo is not None and (not isinstance(fo, dict) or not str(fo.get("param") or "").isidentifier()
                               or not sources(fo.get("from")) or not all(isinstance(x, str) for x in sources(fo["from"]))):
            _problem(p, "error", where, "follow names the items whose selection sets the filter, and the parameter "
                                        "({from: ITEM_ID or [...], param})")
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
    boxes: list[tuple] = []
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
        if spot == "top" and kind != "filters":
            _problem(p, "error", f"{w}.{it['id']}", "the top bar holds filters")
        if kind == "filters" and it.get("filters") is not None and (
                not isinstance(it["filters"], list) or any(x not in fids for x in it["filters"])):
            _problem(p, "error", f"{w}.{it['id']}", "filters lists filter ids of this dashboard")
        bad = set(it.get("attrs") or {}) - ITEM_ATTRS
        if bad:
            _problem(p, "error", f"{w}.{it['id']}", f"attributes an item can't set: {', '.join(sorted(bad))}")
        if spot == "canvas":
            _check_box(p, f"{w}.{it['id']}", it)
            place = (it.get("x"), it.get("y"), it.get("w"), it.get("h"))
            twin = next((o for o, pl in boxes if pl == place), None)
            if twin:
                _problem(p, "warning", f"{w}.{it['id']}", f"it covers {twin} exactly: only one of them shows")
            boxes.append((it["id"], place))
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
    if "top" in lay and (not isinstance(lay["top"], dict) or not isinstance(lay["top"].get("items", []), list)):
        _problem(p, "error", f"{where}.top", "the top bar is {items: [...]}")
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
    for i, f in enumerate(d.get("filters") or []):
        if not isinstance(f, dict):
            continue
        where = f"filters[{i}]"
        o = f.get("options")
        if isinstance(o, dict) and o.get("widget"):
            meta = widgets.get(o["widget"])
            q = next((q for q in (meta or {}).get("params") or [] if q["name"] == o.get("param")), None)
            if meta is None:
                _problem(p, "error", where, f"options: there is no widget {o['widget']!r} on main")
            elif q is None or not (q.get("choices") or q.get("has_lookup")):
                _problem(p, "error", where, f"options: {o['widget']} has no parameter {o.get('param')!r} with choices "
                                            "or a lookup")
            elif tenant and not meta.get("tenant"):
                _problem(p, "error", where, f"options: {o['widget']} isn't tenant-safe")
        elif not f.get("dimension") and options_source(d, f, widgets)[0] is None:
            _problem(p, "warning", where, f"filter {f.get('id')!r} has no options yet: bind a parameter with choices or "
                                          "a lookup to it, pick a widget parameter for its options, or a dimension")
        # What it is bound to: something, and things that mean the same (one set of choices).
        bound = [(it.get("widget"), name) for lay in (d.get("layouts") or {}).values() if isinstance(lay, dict)
                 for _, it in _items(lay) if isinstance(it, dict)
                 for name, b in (it.get("params") or {}).items() if isinstance(b, dict) and b.get("filter") == f.get("id")]
        if not bound:
            _problem(p, "warning", where, f"filter {f.get('label') or f.get('id')!r} isn't bound to any widget: choosing "
                                          "a value changes nothing (bind a widget's parameter to it)")
        sets = {}
        for wname, name in bound:
            q = next((q for q in (widgets.get(wname) or {}).get("params") or [] if q["name"] == name), None)
            if q and q.get("choices"):
                sets.setdefault(tuple(sorted(map(str, q["choices"]))), set()).add(name)
        if len(sets) > 1:
            _problem(p, "warning", where, f"filter {f.get('label') or f.get('id')!r} is bound to parameters with different "
                     f"choices ({', '.join(sorted(n for ns in sets.values() for n in ns))}): its dropdown mixes them; "
                     "bind each to a filter of its own")
        name = f.get("label") or f.get("id")
        fo = f.get("follow")
        if isinstance(fo, dict) and sources(fo.get("from")):
            placed = {it["id"]: it.get("widget") for lay in (d.get("layouts") or {}).values() if isinstance(lay, dict)
                      for _, it in _items(lay) if isinstance(it, dict) and "id" in it}
            for x in sources(fo["from"]):
                if x not in placed:
                    _problem(p, "error", where, f"follow: no item {x!r} in any layout")
                elif placed[x] in widgets and fo.get("param") not in (widgets[placed[x]].get("emits") or []):
                    _problem(p, "warning", where, f"follow: {x} ({placed[x]}) doesn't emit {fo.get('param')!r}, so "
                                                  f"a selection there never sets {name!r}")
        kind, src = options_source(d, f, widgets)
        if kind == "lookup":
            for k, by in lookup_depends(d, src, widgets).items():
                if by is None:
                    _problem(p, "warning", where, f"filter {name!r}: its options depend on {k!r} ({src['widget']}'s "
                                                  f"lookup takes it), but no filter here sets {k}: they won't narrow")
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
        p += _wiring(dev, lay, ids, widgets)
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


def _wiring(dev: str, lay: dict, ids: dict, widgets: dict) -> list[dict]:
    """Connections a layout leaves out (warnings): a widget that takes what another item here emits but isn't
    bound to it; one that takes what a filter sets on the others but isn't bound to that filter; a drawer
    state that opens on a selection none of its widgets uses."""
    p: list[dict] = []
    placed = [(spot, it) for spot, it in _items(lay) if isinstance(it, dict) and it.get("widget") in widgets]
    emits = {it["id"]: set(widgets[it["widget"]].get("emits") or []) for _, it in placed}
    filtered: dict[str, set] = {}                 # param name -> filters bound to it somewhere in this layout
    for _, it in placed:
        for name, b in (it.get("params") or {}).items():
            if isinstance(b, dict) and "filter" in b:
                filtered.setdefault(name, set()).add(b["filter"])
    for spot, it in placed:
        where = f"layouts.{dev}.{spot}.{it['id']}"
        bound = it.get("params") or {}
        star = isinstance(bound.get("*"), dict)
        for q in widgets[it["widget"]].get("params") or []:
            name = q["name"]
            if name in bound or star:
                continue
            feeders = sorted(i for i, e in emits.items() if i != it["id"] and name in e)
            if feeders:
                _problem(p, "warning", where, f"takes {name!r}, which {', '.join(feeders)} emits, but doesn't follow "
                                              f"it: bind {name} to what is selected in {feeders[0]}")
            elif name in filtered:
                _problem(p, "warning", where, f"takes {name!r}, which the filter {sorted(filtered[name])[0]!r} sets on "
                                              "other widgets here, but isn't bound to it: it won't narrow with them")
    for side in ("left", "right"):
        for st in ((lay.get(side) or {}).get("states") or []):
            wh = st.get("when")
            if not isinstance(wh, dict):
                continue
            src = set(sources(wh.get("from")))
            items = [it for it in st.get("items") or [] if isinstance(it, dict) and it.get("widget") in widgets]
            uses = any(isinstance(b, dict) and src & set(sources(b.get("from") or [])) for it in items
                       for b in (it.get("params") or {}).values())
            if items and not uses:
                _problem(p, "warning", f"layouts.{dev}.{side}/{st.get('id')}",
                         f"opens on a selection in {', '.join(sorted(src))}, but none of its widgets takes it: they "
                         "show the same whatever is selected")
    return p


def problems(d, widgets: dict) -> list[dict]:
    p = check_shape(d)
    return p if any(x["level"] == "error" and x["where"] in ("", "layouts") for x in p) else p + check_widgets(d, widgets)


def has_errors(p: list[dict]) -> bool:
    return any(x["level"] == "error" for x in p)


def needs(d: dict, widgets: dict) -> dict[str, list[str]]:
    """Each widget's required parameters: <pg-dashboard> holds a widget back (no request, no error) until its
    bindings give it all of them (a card waits for a location to be picked)."""
    return {n: [q["name"] for q in widgets[n].get("params") or [] if q.get("required")]
            for n in sorted(widgets_used(d)) if n in widgets and any(q.get("required") for q in widgets[n].get("params") or [])}


def options_source(d: dict, f: dict, widgets: dict) -> tuple[str | None, object]:
    """Where a filter's options come from: ("choices", [...]), ("lookup", {widget, param}) or (None, None).
    Its `options` if given; else the choices of the parameters bound to it (all of them, in order), else the
    lookup of the first bound one that has one."""
    def param(widget, name):
        return next((q for q in (widgets.get(widget) or {}).get("params") or [] if q["name"] == name), None)

    o = f.get("options")
    if isinstance(o, dict) and o.get("widget"):
        q = param(o["widget"], o.get("param"))
        if q and q.get("choices"):
            return "choices", [str(c) for c in q["choices"]]
        if q and q.get("has_lookup"):
            return "lookup", {"widget": o["widget"], "param": q["name"]}
        return None, None
    choices: list[str] = []
    lookup = None
    for lay in (d.get("layouts") or {}).values():
        if not isinstance(lay, dict):
            continue
        for _, it in _items(lay):
            for name, b in ((it or {}).get("params") or {}).items() if isinstance(it, dict) else ():
                if isinstance(b, dict) and b.get("filter") == f.get("id"):
                    q = param(it.get("widget") or "", name) or {}
                    choices += [str(c) for c in q.get("choices") or [] if str(c) not in choices]
                    if lookup is None and q.get("has_lookup"):
                        lookup = {"widget": it["widget"], "param": name}
    if choices:
        return "choices", choices
    return ("lookup", lookup) if lookup else (None, None)


def bound_params(d: dict, f: dict, widgets: dict) -> list[dict]:
    """The parameters (their descriptions) bound to a filter, on every item of every layout."""
    out = []
    for lay in (d.get("layouts") or {}).values():
        for _, it in _items(lay) if isinstance(lay, dict) else ():
            for name, b in ((it or {}).get("params") or {}).items() if isinstance(it, dict) else ():
                if isinstance(b, dict) and b.get("filter") == f.get("id"):
                    q = next((q for q in (widgets.get(it.get("widget") or "") or {}).get("params") or []
                              if q["name"] == name), None)
                    if q:
                        out.append(q)
    return out


def choice_display(d: dict, f: dict, widgets: dict) -> dict:
    """How a choices filter shows: `labels` ({value: label}, from the parameters' choices={value: label}) and
    `default` (the value every bound parameter falls back to when the filter is left empty, if they agree): the
    empty option then reads as that value ("Last 12 months"), not "All"."""
    qs = bound_params(d, f, widgets)
    labels = {}
    for q in qs:
        for k, v in (q.get("choice_labels") or {}).items():
            labels.setdefault(str(k), v)
    defaults = {str(q.get("default")) for q in qs if q.get("default") is not None}
    every = qs and all(q.get("default") is not None for q in qs)
    return {**({"labels": labels} if labels else {}),
            **({"default": defaults.pop()} if every and len(defaults) == 1 else {})}


def lookup_depends(d: dict, src: dict, widgets: dict) -> dict[str, str | None]:
    """The parameters a filter's lookup depends on, and the filter that sets each here ({param: filter id or None}):
    one bound to that parameter on the lookup's own widget, else on any widget, else a filter of that id."""
    meta = next((q for q in (widgets.get(src["widget"]) or {}).get("params") or [] if q["name"] == src["param"]), {})
    fids = {f.get("id") for f in d.get("filters") or [] if isinstance(f, dict)}
    own, other = {}, {}
    for lay in (d.get("layouts") or {}).values():
        for _, it in _items(lay) if isinstance(lay, dict) else ():
            for name, b in ((it or {}).get("params") or {}).items() if isinstance(it, dict) else ():
                if isinstance(b, dict) and b.get("filter") in fids:
                    (own if it.get("widget") == src["widget"] else other).setdefault(name, b["filter"])
    return {k: own.get(k) or other.get(k) or (k if k in fids else None) for k in meta.get("lookup_params") or []}


def filter_values(d: dict, widgets: dict, scope=None, dimensions: dict | None = None) -> list[dict]:
    """Each filter with what its dropdown offers: `values` (a list), or `lookup` ({widget, param}: the page asks
    that widget's lookup, which keeps to the tenant itself). Choices are kept to what the tenant is granted in
    the filter's dimension (a tenant granted all of it, or no tenant: every choice); a filter with nothing else
    offers the dimension's values (the tenant's grants, or for staff every value granted to anyone)."""
    out = []
    for f in d.get("filters") or []:
        if not isinstance(f, dict):
            continue
        kind, src = options_source(d, f, widgets)
        dim = f.get("dimension")
        if kind == "lookup":
            dep = {k: by for k, by in lookup_depends(d, src, widgets).items() if by}
            out.append({**f, "values": [], "lookup": src, **({"depends": dep} if dep else {})})
            continue
        choices = list(src or [])
        granted = scope.values(dim) if scope is not None and dim else ()
        if granted and "*" not in granted:
            choices = [c for c in choices if c in granted] if choices else list(granted)
        elif not choices and dim and scope is None:
            choices = list((dimensions or {}).get(dim) or [])
        out.append({**f, "values": choices, **(choice_display(d, f, widgets) if kind == "choices" else {})})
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


def summary(dash: dict, widgets: dict | None = None) -> dict:
    """A dashboard as a list shows it (no layout)."""
    layout = dash.get("layout") or {}
    out = {"name": dash["name"], "title": dash["title"], "description": dash["description"],
           "audience": dash["audience"], "version": (dash.get("published") or {}).get("version"),
           "devices": sorted(k for k in (layout.get("layouts") or {}) if k in DEVICES)}
    if widgets is not None:
        out["widgets"] = sorted(widgets_used(layout))
    return out


# --- writing them (the gallery's builder) --------------------------------------------------------
# Through the widget server's writer login (dashboards_writer: these tables only, no DELETE). Each function is one
# transaction; a WriteError is the editor's to fix (a name taken, a stale draft).

class WriteError(Exception):
    def __init__(self, code: str, status: int, message: str):
        super().__init__(message)
        self.code, self.status, self.message = code, status, message


def _writer():
    import psycopg

    from playground_helpers import _bao, _config
    from playground_helpers.credentials import _url

    data = _bao.read("db-sandbox/static-creds/dashboards_writer")["data"]
    url = _url("postgresql", data["username"], data["password"], _config.sandbox_host(), _config.sandbox_port(),
               _config.sandbox_db(), "sslmode=require")
    return psycopg.connect(url, connect_timeout=10, options="-c statement_timeout=10000")


def blank(title: str, audience: str) -> dict:
    return {"title": title, "description": "", "audience": audience, "filters": [],
            "layouts": {"desktop": {"canvas": []}, "tablet": {"derived_from": "desktop"},
                        "phone": {"derived_from": "desktop"}}}


def create(name: str, layout: dict, by: str) -> int:
    """A new dashboard with its first version, a draft."""
    if not NAME.match(name or ""):
        raise WriteError("param_invalid", 400, "names: lowercase letters, digits and dashes, starting with a letter")
    from psycopg.types.json import Jsonb

    with _writer() as con, con.transaction():
        if con.execute("SELECT 1 FROM dashboards.dashboards WHERE name = %s", (name,)).fetchone():
            raise WriteError("name_taken", 409, f"there is already a dashboard {name!r} (perhaps archived)")
        con.execute("INSERT INTO dashboards.dashboards (name, title, created_by) VALUES (%s, %s, %s)",
                    (name, layout.get("title") or name, by))
        con.execute("INSERT INTO dashboards.versions (dashboard, version, status, layout, created_by) "
                    "VALUES (%s, 1, 'draft', %s, %s)", (name, Jsonb(layout), by))
    return 1


def _current(con, name: str) -> tuple[int, str, int]:
    """(current version, its status, the highest version number) with the rows locked; WriteError if none. The
    current version is the latest that isn't a discarded draft."""
    rows = con.execute("SELECT version, status FROM dashboards.versions WHERE dashboard = %s ORDER BY version DESC "
                       "FOR UPDATE", (name,)).fetchall()
    if not rows:
        raise WriteError("not_found", 404, f"no dashboard {name!r}")
    cur = next(((v, s) for v, s in rows if s != "discarded"), None)
    if cur is None:
        raise WriteError("not_found", 404, f"{name} has only discarded drafts: restore one from History")
    return cur[0], cur[1], rows[0][0]


def save_draft(name: str, layout: dict, base: int, by: str) -> int:
    """Save the layout as the draft: the current version, if it is a draft and still the one the editor started
    from (`base`), else a new draft after the latest. Returns the draft's version."""
    from psycopg.types.json import Jsonb

    with _writer() as con, con.transaction():
        cur, status, top = _current(con, name)
        if cur != base:
            raise WriteError("stale_draft", 409, f"{name} has changed since you opened it (now version {cur}): "
                                                 "reload to see the latest")
        con.execute("UPDATE dashboards.dashboards SET title = %s WHERE name = %s", (layout.get("title") or name, name))
        if status == "draft":
            con.execute("UPDATE dashboards.versions SET layout = %s, created_by = %s, created_at = now() "
                        "WHERE dashboard = %s AND version = %s", (Jsonb(layout), by, name, cur))
            return cur
        con.execute("INSERT INTO dashboards.versions (dashboard, version, status, layout, created_by) "
                    "VALUES (%s, %s, 'draft', %s, %s)", (name, top + 1, Jsonb(layout), by))
        return top + 1


def _set_aside(con, name: str, version: int, by: str, why: str) -> None:
    con.execute("UPDATE dashboards.versions SET status = 'discarded', note = concat_ws(' · ', note, %s::text) "
                "WHERE dashboard = %s AND version = %s AND status = 'draft'", (f"{why} by {by}", name, version))


def discard(name: str, base: int, by: str) -> int | None:
    """Set the draft (`base`, the current version) aside: it is kept as 'discarded' (History brings it back) and
    the dashboard is back at its latest published version, which is returned (None: never published)."""
    with _writer() as con, con.transaction():
        cur, status, _ = _current(con, name)
        if cur != base or status != "draft":
            raise WriteError("stale_draft", 409, f"version {base} of {name} isn't its current draft: reload")
        _set_aside(con, name, cur, by, "discarded")
        row = con.execute("SELECT max(version) FROM dashboards.versions WHERE dashboard = %s AND status = 'published'",
                          (name,)).fetchone()
        return row[0] if row else None


def restore(name: str, version: int, base: int, by: str) -> int:
    """Make an earlier version (a draft, a discarded draft or a published one) the draft again, as a new version.
    A current draft (`base`) is set aside first (kept, as 'discarded')."""
    with _writer() as con, con.transaction():
        cur, status, top = _current(con, name)
        if cur != base:
            raise WriteError("stale_draft", 409, f"{name} has changed since you opened it (now version {cur}): reload")
        if con.execute("SELECT 1 FROM dashboards.versions WHERE dashboard = %s AND version = %s",
                       (name, version)).fetchone() is None:
            raise WriteError("not_found", 404, f"{name} has no version {version}")
        if status == "draft":
            _set_aside(con, name, cur, by, f"set aside for version {version}")
        con.execute("INSERT INTO dashboards.versions (dashboard, version, status, layout, note, created_by) "
                    "SELECT dashboard, %s, 'draft', layout, %s, %s FROM dashboards.versions "
                    "WHERE dashboard = %s AND version = %s", (top + 1, f"from version {version}", by, name, version))
        return top + 1


def publish(name: str, version: int, note: str, by: str) -> int:
    """Publish the draft `version` (it must be the latest, and a draft; the caller has checked it)."""
    with _writer() as con, con.transaction():
        row = con.execute("SELECT version, status FROM dashboards.versions WHERE dashboard = %s ORDER BY version DESC LIMIT 1 "
                          "FOR UPDATE", (name,)).fetchone()
        if row is None or row[0] != version or row[1] != "draft":
            raise WriteError("stale_draft", 409, f"version {version} of {name} isn't its latest draft")
        con.execute("UPDATE dashboards.versions SET status = 'published', note = %s, created_by = %s, created_at = now() "
                    "WHERE dashboard = %s AND version = %s", (note or None, by, name, version))
        con.execute("UPDATE dashboards.dashboards SET archived_at = NULL WHERE name = %s", (name,))
    return version


def rollback(name: str, version: int, by: str) -> int:
    """Publish an earlier version's layout again, as a new version."""
    with _writer() as con, con.transaction():
        src = con.execute("SELECT layout FROM dashboards.versions WHERE dashboard = %s AND version = %s",
                          (name, version)).fetchone()
        if src is None:
            raise WriteError("not_found", 404, f"{name} has no version {version}")
        cur, status, latest = _current(con, name)
        if status == "draft":          # an open draft is set aside (kept: History brings it back)
            _set_aside(con, name, cur, by, f"set aside when version {version} was published again")
        con.execute("INSERT INTO dashboards.versions (dashboard, version, status, layout, note, created_by) "
                    "SELECT %s, %s, 'published', layout, %s, %s FROM dashboards.versions WHERE dashboard = %s AND version = %s",
                    (name, latest + 1, f"rolled back to version {version}", by, name, version))
    return latest + 1


def history(name: str) -> list[dict]:
    with _connect() as con:
        return [{"version": v, "status": s, "note": n, "by": b, "at": a} for v, s, n, b, a in con.execute(
            "SELECT version, status, note, created_by, created_at::text FROM dashboards.versions "
            "WHERE dashboard = %s ORDER BY version DESC", (name,))]


def archive(name: str, by: str) -> bool:
    with _writer() as con, con.transaction():
        return con.execute("UPDATE dashboards.dashboards SET archived_at = now() WHERE name = %s AND archived_at IS NULL "
                           "RETURNING name", (name,)).fetchone() is not None


def assign(name: str, rule: dict, note: str, by: str) -> int:
    from psycopg.types.json import Jsonb

    with _writer() as con, con.transaction():
        have = con.execute("SELECT id FROM dashboards.assignments WHERE dashboard = %s AND removed_at IS NULL AND rule = %s",
                           (name, Jsonb(rule))).fetchone()
        if have:
            return have[0]
        return con.execute("INSERT INTO dashboards.assignments (dashboard, rule, note, created_by) VALUES (%s, %s, %s, %s) "
                           "RETURNING id", (name, Jsonb(rule), note or None, by)).fetchone()[0]


def unassign(name: str, rule_id: int, by: str) -> bool:
    with _writer() as con, con.transaction():
        return con.execute("UPDATE dashboards.assignments SET removed_at = now(), removed_by = %s WHERE id = %s AND "
                           "dashboard = %s AND removed_at IS NULL RETURNING id", (by, rule_id, name)).fetchone() is not None
