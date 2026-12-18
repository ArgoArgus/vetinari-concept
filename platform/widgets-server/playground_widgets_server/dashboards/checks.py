"""A layout's problems ({level, where, message}): its structure (check_shape), then against the widgets on main
(check_widgets: what exists, is tenant-safe, takes and emits what it is wired to), and connections it leaves out
(warnings). An error stops publishing; a warning doesn't."""

from __future__ import annotations

from .filters import lookup_depends, options_source
from .layout import ACTIONS, AUDIENCES, DEVICES, GRID, ID, ITEM_ATTRS, KINDS, MODES, _items, sources, widgets_used


def _problem(problems: list, level: str, where: str, message: str) -> None:
    problems.append({"level": level, "where": where, "message": message})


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
    _check_export(p, d)
    return p


def _check_export(p: list, d: dict) -> None:
    """export: what viewers may export ({pdf: true, orientation, leave_out: [item ids]}; the builder's Export)."""
    ex = d.get("export")
    if ex is None:
        return
    if not isinstance(ex, dict) or set(ex) - {"pdf", "orientation", "leave_out"}:
        _problem(p, "error", "export", "export is {pdf: true or false, orientation, leave_out: [item ids]}")
        return
    if not isinstance(ex.get("pdf", False), bool):
        _problem(p, "error", "export.pdf", "pdf is true (viewers may export it as a PDF) or false")
    if ex.get("orientation") not in (None, "landscape", "portrait"):
        _problem(p, "error", "export.orientation", "orientation is landscape or portrait")
    out = ex.get("leave_out")
    if out is not None and (not isinstance(out, list) or not all(isinstance(x, str) for x in out)):
        _problem(p, "error", "export.leave_out", "leave_out lists item ids")
    elif out:
        ids = {it.get("id") for lay in d["layouts"].values() if isinstance(lay, dict)
               for _, it in _items(lay) if isinstance(it, dict)}
        for x in out:
            if x not in ids:
                _problem(p, "warning", "export.leave_out", f"no item {x!r} to leave out")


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
        acts = (it.get("attrs") or {}).get("actions")
        if acts is not None and (not isinstance(acts, (str, bool)) or (
                isinstance(acts, str) and set(acts.replace(",", " ").split()) - ACTIONS)):
            _problem(p, "error", f"{w}.{it['id']}", "actions lists view and/or save (actions: \"view save\")")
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


def check_widgets(d: dict, widgets: dict) -> list[dict]:
    """What is wrong with the dashboard against the widgets (name -> metadata, as the registry has them): each
    filter, then each device's own layout."""
    p: list[dict] = []
    tenant = d.get("audience") == "tenant"
    for i, f in enumerate(d.get("filters") or []):
        if isinstance(f, dict):
            _check_filter(p, d, f"filters[{i}]", f, widgets, tenant)
    for dev, lay in (d.get("layouts") or {}).items():
        if isinstance(lay, dict) and "derived_from" not in lay:
            _check_device(p, d, dev, lay, widgets, tenant)
    return p


def _check_filter(p: list, d: dict, where: str, f: dict, widgets: dict, tenant: bool) -> None:
    """A filter: where its options come from, what it is bound to, what sets it (follow), what its lookup needs."""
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


def _check_device(p: list, d: dict, dev: str, lay: dict, widgets: dict, tenant: bool) -> None:
    """One device's layout: its widgets (on main, tenant-safe, given what they need, fed what they take), the
    connections it leaves out, and its drawers' states (opened by something that emits what they wait for)."""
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
