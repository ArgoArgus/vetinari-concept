"""What a dashboard's filters offer: where each one's options come from (a parameter's choices or lookup, or a
dimension), how a choices filter shows, what a lookup depends on, and each filter's values for a tenant or staff."""

from __future__ import annotations

from .layout import _items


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
